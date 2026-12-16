# -*- coding: utf-8 -*-
"""Q1028: Q1027 と Q690 の XM コストの食い違いはどこから来るか。事前登録_q1028.md（変更しない）。
【出典】2026-12-17 対話・taichi「Q1028 も進めて」。Q1027（通貨 −0.09R/件）と Q690（−0.024R/件）の食い違い。
【データ】Q1027 の trades_q1027_{A,B}.csv、Dukascopy H1、XM の M1、winnote の Spread_XM（XM・KIWAMI）、XM デモの台帳。
【判定（事前固定）】通貨全体の比の中央値が 0.8〜1.25 なら前提が成り立つ。Q1027 側だけ成り立つ→Q1027 が正しい側、Q690 側だけ→Q690 が正しい側、他は未確定。
使い方: venv_forward の python で  python kensho_s21_xmcost_gap_q1028.py"""
import glob, json, os, sys, time
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
FE = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(FE, "s21-h1-ml-rr-weekcap-q515")); sys.path.insert(0, os.path.join(FE, "s21-rollover-fx-q1027"))
sys.path.insert(2, os.path.join(HERE, "..", "..", "..", "_データ", "fetch"))
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21_noweekend_q533 as Z
import kensho_s21_rollover_fx_q1027 as Q27

KENSHO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WS = os.path.dirname(KENSHO)
DUKA = os.path.join(WS, "作業層", "大容量", "market_data", "H1")
FWD = os.path.join(WS, "作業層", "大容量", "market_data_forward", "H1")
XD = os.path.join(WS, "作業層", "大容量", "market_data_xm", "mt5_data", "XMTrading-MT5 3", "M1")
SD = os.path.join(KENSHO, "lab-ops", "trade", "winnote", "S21")
SPEC = pd.read_csv(os.path.join(KENSHO, "lab-ops", "trade", "winnote", "symbol_specs_20261101_0006.csv")).set_index("name")["point"]
T0, T1 = pd.Timestamp("2021-01-04", tz="UTC"), pd.Timestamp("2024-06-15", tz="UTC")
H0, H1_ = pd.Timestamp("2026-09-01", tz="UTC"), pd.Timestamp("2026-10-27", tz="UTC")
P0, P1 = Q27.P0, Q27.P1
FX = Q27.FX
BAND = (0.8, 1.25)


def live(label):
    fs = sorted(glob.glob(os.path.join(SD, f"spreads_{'XM_KIWAMI' if label == 'XM_KIWAMI' else 'XM'}_2026*.csv")))
    x = pd.concat([pd.read_csv(f) for f in fs]); x = x[(x["live"] == 1) & (x["label"] == label)].copy()
    x["t"] = pd.to_datetime(x["hour_utc"]).dt.tz_localize("UTC"); x = x[(x["t"] >= P0) & (x["t"] <= P1)]; x["h"] = x["t"].dt.hour
    x["bp_max"] = x["spr_max"] / x["mid"] * 1e4
    return x


def cost_table_label(label):
    """Q1027.cost_table と同じ作り。label だけ替える（KIWAMI 用）。"""
    x = live(label); rows = []
    for s in Q27.J.SYMS15:
        d = pd.read_parquet(os.path.join(FWD, f"{s}.parquet")); d = d[(d["time"] >= P0) & (d["time"] <= P1) & (d["high"] != d["low"])]
        dk = ((d["ask_open"] - d["open"]).clip(lower=0) / d["open"] * 1e4).groupby(d["time"].dt.hour).median()
        xs = x[x["sym"] == s]; xm = xs.groupby("h")["rel_bp"].median(); xx = xs.groupby("h")["bp_max"].median()
        for h in range(24):
            rows.append(dict(sym=s, h=h, duka_bp=float(dk.get(h, np.nan)), xm_med_bp=float(xm.get(h, np.nan)), xm_max_bp=float(xx.get(h, np.nan)), n_xm=int((xs["h"] == h).sum())))
    t = pd.DataFrame(rows); t["extra_med_bp"] = t["xm_med_bp"] - t["duka_bp"]; t["extra_max_bp"] = t["xm_max_bp"] - t["duka_bp"]
    for c in ["extra_med_bp", "extra_max_bp"]:
        t[c + "_filled"] = t[c].isna(); t[c] = t[c].fillna(t.groupby("sym")[c].transform("median"))
    return t


def main():
    t0 = time.time(); res = dict(qid="Q1028", run_at=time.strftime("%Y-%m-%d %H:%M"), fx=FX)
    A = pd.read_csv(os.path.join(FE, "s21-rollover-fx-q1027", "results", "trades_q1027_A.csv"))
    A["entry"] = pd.to_datetime(A["entry"], utc=True)
    T = A[A["fx"] & (A["entry"] >= T0) & (A["entry"] < T1)].copy()
    XL = live("XM")
    rows = []
    for s in FX:
        g = T[T["sym"] == s]
        if not len(g): continue
        # Dukascopy 過去（入る足）
        d = pd.read_parquet(os.path.join(DUKA, f"{s}.parquet"), columns=["time", "open", "ask_open"]).set_index("time")
        dk = ((d["ask_open"] - d["open"]).clip(lower=0) / d["open"] * 1e4).reindex(g["entry"]).to_numpy()
        # Dukascopy 参照 2026（時刻別）
        f = pd.read_parquet(os.path.join(FWD, f"{s}.parquet")); f = f[(f["time"] >= P0) & (f["time"] <= P1) & (f["high"] != f["low"])]
        dref = ((f["ask_open"] - f["open"]).clip(lower=0) / f["open"] * 1e4).groupby(f["time"].dt.hour).median()
        # XM の列（M1）: 過去は入る足の最初の 1 分、参照は 2026-09-01〜10-27 の時刻別の中央値
        m = pd.read_parquet(os.path.join(XD, f"{s}.parquet"), columns=["time", "open", "spread"])
        pt = float(SPEC[s]); m["bp"] = (m["spread"] * pt / m["open"] * 1e4).where(m["spread"] > 0)
        mi = m.set_index("time")["bp"]; xh = mi.reindex(g["entry"]).to_numpy()
        mr = m[(m["time"] >= H0) & (m["time"] < H1_)]; xref = mr.groupby(mr["time"].dt.hour)["bp"].median()
        # k（Q690 と同じ作り）: 実測 ÷ XM の列の参照
        ls = XL[XL["sym"] == s]; lv = ls.groupby("h").agg(v=("rel_bp", "median"), n=("rel_bp", "size"))
        kall = float(ls["rel_bp"].median() / mr["bp"].median())
        kh = {h: (float(lv.loc[h, "v"] / xref[h]) if h in lv.index and lv.loc[h, "n"] >= 3 and h in xref.index and xref[h] > 0 else kall) for h in range(24)}
        eh = g["ent_h"].to_numpy()
        gg = g.assign(duka_hist=dk, duka_ref=dref.reindex(eh).to_numpy(), xm_hist=xh, xm_ref=xref.reindex(eh).to_numpy(), k=[kh[h] for h in eh],
                      xm_live=lv["v"].reindex(eh).to_numpy())
        rows.append(gg)
    G = pd.concat(rows, ignore_index=True)
    G["r_duka"] = G["duka_hist"] / G["duka_ref"]; G["r_xm"] = G["xm_hist"] / G["xm_ref"]
    G["to_R"] = G["px"] / 1e4 / G["D"]
    G["d1027"] = G["R_xm_med"] - G["R_duka"]                                   # Q1027 の上乗せ（R・負）
    G["d690"] = -(G["k"] * G["xm_hist"] - G["duka_hist"]) * G["to_R"]          # Q690 型の上乗せ（R）
    # 分解: Q1027 = −(xm_live − duka_ref) * to_R ・ Q690 型 = −(k*xm_hist − duka_hist) * to_R。k*xm_ref ≈ xm_live
    G["c_duka_drift"] = -(G["duka_hist"] - G["duka_ref"]) * G["to_R"]          # Dukascopy の過去と 2026 の差の寄与（Q690 型 − Q1027 のうち）
    G["c_xm_drift"] = -(G["k"] * (G["xm_hist"] - G["xm_ref"])) * G["to_R"]      # XM の列の過去と 2026 の差の寄与
    G.to_csv(os.path.join(HERE, "results", "fx_trades_q1028.csv"), index=False)
    by = G.groupby("sym").agg(n=("R", "size"), n_xm=("xm_hist", lambda v: int(v.notna().sum())), r_duka=("r_duka", "median"), r_xm=("r_xm", "median"),
                              duka_hist_bp=("duka_hist", "median"), duka_ref_bp=("duka_ref", "median"), xm_hist_bp=("xm_hist", "median"), xm_ref_bp=("xm_ref", "median"),
                              xm_live_bp=("xm_live", "median"), k=("k", "median"), d1027=("d1027", "mean"), d690=("d690", "mean"))
    res["by_sym"] = by.round(4).reset_index().to_dict("records")
    rd, rx = float(by["r_duka"].median()), float(by["r_xm"].median())
    ok1027, ok690 = BAND[0] <= rd <= BAND[1], BAND[0] <= rx <= BAND[1]
    res["premise"] = dict(duka_hist_over_2026=rd, xm_col_hist_over_2026=rx, Q1027_holds=ok1027, Q690_holds=ok690)
    v = G.dropna(subset=["d690"])
    res["per_trade_R"] = dict(n=int(len(G)), n_with_xm=int(len(v)), d1027_mean=float(G["d1027"].mean()), d1027_same=float(v["d1027"].mean()), d690_mean=float(v["d690"].mean()),
                              gap=float(v["d690"].mean() - v["d1027"].mean()), c_duka_drift=float(v["c_duka_drift"].mean()), c_xm_drift=float(v["c_xm_drift"].mean()),
                              resid=float((v["d690"] - v["d1027"] - v["c_duka_drift"] - v["c_xm_drift"]).mean()))
    # 年ごとの比（参考）
    G["yr"] = G["entry"].dt.year
    res["ratio_by_year"] = G.groupby("yr")[["r_duka", "r_xm"]].median().round(3).reset_index().to_dict("records")
    res["verdict"] = ("Q1027 のコストが正しい側" if ok1027 and not ok690 else "Q690 のコストが正しい側" if ok690 and not ok1027 else "未確定")
    # 2026 の水準の照らし合わせ（参考）: デモの入口スプレッド
    tr = pd.read_csv(os.path.join(SD, "trades.csv")); tr = tr[tr["sym"].isin(FX) & tr["spread_pts"].notna() & tr["entry_px"].notna()].copy()
    tr["bp"] = tr["spread_pts"] * tr["sym"].map(lambda s: float(SPEC[s])) / tr["entry_px"] * 1e4
    lv_all = XL[XL["sym"].isin(FX)].groupby("sym")["rel_bp"].median()
    res["demo_2026"] = [dict(sym=s, n=int((tr["sym"] == s).sum()), demo_bp=round(float(tr.loc[tr["sym"] == s, "bp"].median()), 3) if (tr["sym"] == s).any() else None,
                             xm_live_bp=round(float(lv_all.get(s, np.nan)), 3), xm_ref_col_bp=round(float(by.loc[s, "xm_ref_bp"]), 3) if s in by.index else None,
                             k_x_ref=round(float(by.loc[s, "k"] * by.loc[s, "xm_ref_bp"]), 3) if s in by.index else None,
                             duka_ref_bp=round(float(by.loc[s, "duka_ref_bp"]), 3) if s in by.index else None) for s in FX]
    # KIWAMI: コスト表を作り直して Q1027 の A・B に当てる
    ck = cost_table_label("XM_KIWAMI"); ck.to_csv(os.path.join(HERE, "results", "cost_table_kiwami_q1028.csv"), index=False)
    em = ck.set_index(["sym", "h"])["extra_med_bp"]
    res["kiwami"] = {}; P = {}
    for k in ("A", "B"):
        t = pd.read_csv(os.path.join(FE, "s21-rollover-fx-q1027", "results", f"trades_q1027_{k}.csv"))
        for c in ("entry", "exit"): t[c] = pd.to_datetime(t[c], utc=True)
        t["R_kiwami"] = t["R_duka"] - em.reindex(list(zip(t["sym"], t["ent_h"]))).to_numpy() * t["px"] / 1e4 / t["D"]
        out = {}
        for col in ("R_duka", "R_xm_med", "R_kiwami"):
            st, p = Q27.summarize(t, None, col); P[(k, col)] = p
            out[col] = {x: st[x] for x in ("n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "fx_n", "fx_total_R", "fx_mean_R", "nonfx_total_R")}
        res["kiwami"][k] = out
    a, b = res["kiwami"]["A"]["R_kiwami"], res["kiwami"]["B"]["R_kiwami"]
    j = pd.concat([P[("A", "R_kiwami")].rename("A"), P[("B", "R_kiwami")].rename("B")], axis=1).fillna(0.0)
    res["kiwami_B_vs_A"] = dict(t_B_gt_A=bool(b["t"] > a["t"]), annR_per_dd_B_ge_A=bool(b["annual_R_per_dd"] >= a["annual_R_per_dd"]), fx_total_B_gt_A=bool(b["fx_total_R"] > a["fx_total_R"]),
                                daily_diff_t=float(K.tstat((j["B"] - j["A"]).to_numpy())))
    res["kiwami_verdict"] = "KIWAMI なら通貨は残す候補" if a["fx_mean_R"] > 0 else "KIWAMI でも通貨は 0 以下"
    cf = ck[ck["sym"].isin(FX)]
    res["kiwami_fx_bp"] = dict(xm_med=float(cf["xm_med_bp"].mean()), duka=float(cf["duka_bp"].mean()), extra=float(cf["extra_med_bp"].mean()), filled=int(ck["extra_med_bp_filled"].sum()))
    res["sec"] = round(time.time() - t0)
    json.dump(res, open(os.path.join(HERE, "results", "result_q1028.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps({k: res[k] for k in ("premise", "per_trade_R", "verdict", "kiwami_verdict", "kiwami_B_vs_A", "kiwami_fx_bp", "ratio_by_year")}, ensure_ascii=False, indent=1, default=str))
    print(by.round(3).to_string()); print(pd.DataFrame(res["demo_2026"]).to_string())
    for k in ("A", "B"):
        for col, r in res["kiwami"][k].items(): print(k, col, {x: round(y, 4) if isinstance(y, float) else y for x, y in r.items()})
    print("done", res["sec"], "s")


if __name__ == "__main__":
    main()
