# -*- coding: utf-8 -*-
"""Q1027: S21（Q534 E1）の通貨ペアで、判断の足が 21・22・23 時 UTC の合図を捨てる版（B）は、XM の時刻別の実測スプレッドで直したコストで今の版（A）より良いか。
事前登録_q1027.md（変更しない）。
【出典】2026-12-16 対話・taichi「検証に予約して」「Q1027 を最上位に上げて今すぐ検証して」。XM デモの通貨 173 件 −13.8R、11-17 23:00 UTC の USDJPY 1 件（入口スプレッド 27 ポイント）、Q539・Q584。
【データ】Dukascopy H1 15 銘柄（作業層/大容量/market_data/H1）。WF 2014-10〜2025-09。最終 1 年は使わない。
　XM の実測: 検証/lab-ops/trade/winnote/S21/spreads_XM_2026{11,12}.csv（live=1・label=XM）。同じ期間の Dukascopy: 作業層/大容量/market_data_forward/H1。
【判定（事前固定）】XM（中央値）のコストで: 支持＝全体の日次 t_B > t_A かつ 年R÷最大下落 B ≥ A かつ 通貨の合計 R B > A。未確定＝通貨の合計 R B > A だが残りのどちらかが A 以下。棄却＝通貨の合計 R B ≤ A。
【捨てた案の数】2。【知識の締め切り】Opus 2026-06。【委託】なし。
使い方: venv_forward の python で  python kensho_s21_rollover_fx_q1027.py --data <market_data/H1> [--out results]   （--cost-only でコスト表だけ作る）"""
import argparse, json, os, sys, time
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
Q515 = os.path.join(HERE, "..", "s21-h1-ml-rr-weekcap-q515")
sys.path.insert(0, Q515)
sys.path.insert(1, os.path.join(HERE, "..", "..", "..", "_データ", "fetch"))
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21d_relthr_wf_q519 as Q
import kensho_s21f_newjpy_q524 as J
import kensho_s21_noweekend_q533 as Z
import kensho_s21_reopen_q534 as E

QID = "Q1027"
YEARS = list(range(2014, 2025))
CUT_HOURS = (21, 22, 23)
FX = [s for s in J.SYMS15 if K.CLASS[s] == 0]
KENSHO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WS = os.path.dirname(KENSHO)
XM_FILES = [os.path.join(KENSHO, "lab-ops", "trade", "winnote", "S21", f"spreads_XM_2026{m}.csv") for m in ("11", "12")]
FWD_H1 = os.path.join(WS, "作業層", "大容量", "market_data_forward", "H1")
P0, P1 = pd.Timestamp("2026-11-04 12:00", tz="UTC"), pd.Timestamp("2026-12-15 23:00", tz="UTC")


def cost_table():
    """extra_bp[sym][h] = XM の実測（rel_bp の中央値・最大版）− Dukascopy の入る足の (ask_open−open)/open の中央値。h は入る足の時刻（UTC）。"""
    x = pd.concat([pd.read_csv(f) for f in XM_FILES])
    x = x[(x["live"] == 1) & (x["label"] == "XM")].copy()
    x["t"] = pd.to_datetime(x["hour_utc"]).dt.tz_localize("UTC")
    x = x[(x["t"] >= P0) & (x["t"] <= P1)]
    x["h"] = x["t"].dt.hour
    x["bp_max"] = x["spr_max"] / x["mid"] * 1e4
    rows = []
    for s in J.SYMS15:
        d = pd.read_parquet(os.path.join(FWD_H1, f"{s}.parquet"))
        d = d[(d["time"] >= P0) & (d["time"] <= P1) & (d["high"] != d["low"])]
        dk = ((d["ask_open"] - d["open"]).clip(lower=0) / d["open"] * 1e4).groupby(d["time"].dt.hour).median()
        xs = x[x["sym"] == s]
        xm = xs.groupby("h")["rel_bp"].median(); xx = xs.groupby("h")["bp_max"].median()
        for h in range(24):
            rows.append(dict(sym=s, h=h, duka_bp=float(dk.get(h, np.nan)), xm_med_bp=float(xm.get(h, np.nan)), xm_max_bp=float(xx.get(h, np.nan)),
                             n_xm=int((xs["h"] == h).sum()), n_duka=int((d["time"].dt.hour == h).sum())))
    t = pd.DataFrame(rows)
    t["extra_med_bp"] = t["xm_med_bp"] - t["duka_bp"]; t["extra_max_bp"] = t["xm_max_bp"] - t["duka_bp"]
    # 欠け（その時刻の実測が無い）は、その銘柄の全時刻の中央値で埋める（記録に残す）
    for c in ["extra_med_bp", "extra_max_bp"]:
        t[c + "_filled"] = t[c].isna()
        t[c] = t[c].fillna(t.groupby("sym")[c].transform("median"))
    return t


def drop_fx_hours(PP, data):
    out = {}
    for s, (idx, pr) in PP.items():
        if K.CLASS[s] == 0:
            h = data[s]["time"].iloc[idx].dt.hour.to_numpy()
            keep = ~np.isin(h, CUT_HOURS)
            out[s] = (idx[keep], pr[keep])
        else:
            out[s] = (idx, pr)
    return out


def add_costs(tr, data, ct):
    """取引ごとに 判断の時刻・入る時刻・R_xm_med・R_xm_max を足す。入口のスプレッドの差だけを当てる。"""
    em = ct.set_index(["sym", "h"])["extra_med_bp"]; ex = ct.set_index(["sym", "h"])["extra_max_bp"]
    dec_h, ent_h, px, D = [], [], [], []
    for s, i in zip(tr["sym"], tr["i"]):
        o = data[s]
        dec_h.append(int(o["time"].iloc[i].hour)); ent_h.append(int(o["time"].iloc[i + 1].hour))
        px.append(float(o["d"]["open"].iloc[i + 1])); D.append(float(o["D"][i]))
    tr = tr.assign(dec_h=dec_h, ent_h=ent_h, px=px, D=D)
    k = list(zip(tr["sym"], tr["ent_h"]))
    tr["extra_med_bp"] = em.reindex(k).to_numpy(); tr["extra_max_bp"] = ex.reindex(k).to_numpy()
    tr["R_duka"] = tr["R"]
    tr["R_xm_med"] = tr["R"] - tr["extra_med_bp"] * tr["px"] / 1e4 / tr["D"]
    tr["R_xm_max"] = tr["R"] - tr["extra_max_bp"] * tr["px"] / 1e4 / tr["D"]
    tr["fx"] = tr["sym"].map(lambda s: K.CLASS[s] == 0)
    return tr


def summarize(tr, s0s1, col):
    t2 = tr.assign(R=tr[col])
    p = pd.concat([K.daily(g, W.TS(Y), W.TS(Y + 1), 1.0) for Y, g in t2.groupby("fold")]).groupby(level=0).sum()
    st = Z.stats(t2, p, len(YEARS))
    fx = t2[t2["fx"]]
    st.update(fx_n=int(len(fx)), fx_total_R=float(fx["R"].sum()), fx_mean_R=float(fx["R"].mean()),
              nonfx_total_R=float(t2.loc[~t2["fx"], "R"].sum()))
    return st, p


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--out", default=os.path.join(HERE, "results"))
    ap.add_argument("--cost-only", action="store_true"); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True); t0 = time.time()
    ct = cost_table(); ct.to_csv(os.path.join(a.out, "cost_table_q1027.csv"), index=False)
    print("コスト表 済（欠けを埋めた行: med %d・max %d）" % (ct["extra_med_bp_filled"].sum(), ct["extra_max_bp_filled"].sum()), flush=True)
    if a.cost_only:
        return
    dataw = {}
    for s in J.SYMS15:
        o = J.make(K.load(a.data, s), s); Rw, Xw = Z.labels_wk(o["d"], s)
        dataw[s] = dict(o, R=Rw, X=Xw, _sr=E.since_reopen(o["d"]))
    print(f"データ準備 済 {time.time()-t0:.0f}s", flush=True)
    TR = {"A": [], "B": []}
    for Y in YEARS:
        t1 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1)
        mw, _ = Q.train_window(dataw, s0, None)
        Pw = K.predict(mw, dataw, s0 - Q.WARM, s1); PPw = J.apply_thr(dataw, Pw, J.thr_series(dataw, Pw), s0)
        PA = E.block(PPw, dataw, 1)
        trA = K.run_policy(dataw, PA, 0.0).assign(fold=Y)
        trB = K.run_policy(dataw, drop_fx_hours(PA, dataw), 0.0).assign(fold=Y)
        TR["A"].append(trA); TR["B"].append(trB)
        print(f"{Y}: A n={len(trA)} sum={trA['R'].sum():.0f} | B n={len(trB)} sum={trB['R'].sum():.0f} | {time.time()-t1:.0f}s", flush=True)
    res = dict(qid=QID, run_at=time.strftime("%Y-%m-%d %H:%M"), cut_hours=CUT_HOURS, fx=FX, note="R 単位・H1・WF 2014-10〜2025-09・Q534 E1・参考")
    T = {}; P = {}
    for k in TR:
        tr = add_costs(pd.concat(TR[k], ignore_index=True), dataw, ct); T[k] = tr
        tr.to_csv(os.path.join(a.out, f"trades_q1027_{k}.csv"), index=False)
        res[k] = {}
        for col in ["R_duka", "R_xm_med", "R_xm_max"]:
            st, p = summarize(tr, None, col); res[k][col] = st; P[(k, col)] = p
    # 再現の確認（A の Duka は Q534 E1: 28,888 件・+1,335R）
    res["reproduce_Q534_E1"] = dict(n=res["A"]["R_duka"]["n"], total_R=round(res["A"]["R_duka"]["total_R"], 1), ok=bool(res["A"]["R_duka"]["n"] == 28888))
    res["daily_diff_B_minus_A"] = {}
    for col in ["R_duka", "R_xm_med", "R_xm_max"]:
        j = pd.concat([P[("A", col)].rename("A"), P[("B", col)].rename("B")], axis=1).fillna(0.0)
        res["daily_diff_B_minus_A"][col] = dict(t=K.tstat((j["B"] - j["A"]).to_numpy()), mean_R_per_day=float((j["B"] - j["A"]).mean()))
    # 記述: A の通貨の判断時刻ごと
    fa = T["A"][T["A"]["fx"]]
    res["A_fx_by_decision_hour"] = fa.groupby("dec_h").agg(n=("R", "size"), duka=("R_duka", "mean"), xm_med=("R_xm_med", "mean"), xm_max=("R_xm_max", "mean")).round(4).reset_index().to_dict("records")
    cfx = ct[ct["sym"].isin(FX)]
    ent_cut = [(h + 1) % 24 for h in CUT_HOURS]
    res["fx_extra_bp_by_entry_hour"] = cfx.groupby("h")[["duka_bp", "xm_med_bp", "xm_max_bp", "extra_med_bp", "extra_max_bp"]].mean().round(3).reset_index().to_dict("records")
    res["fx_extra_bp_cut_vs_other"] = dict(cut_entry_hours=ent_cut,
                                         cut=cfx[cfx["h"].isin(ent_cut)][["extra_med_bp", "extra_max_bp"]].mean().round(3).to_dict(),
                                         other=cfx[~cfx["h"].isin(ent_cut)][["extra_med_bp", "extra_max_bp"]].mean().round(3).to_dict())
    A, B = res["A"]["R_xm_med"], res["B"]["R_xm_med"]
    c1 = B["t"] > A["t"]; c2 = B["annual_R_per_dd"] >= A["annual_R_per_dd"]; c3 = B["fx_total_R"] > A["fx_total_R"]
    res["criteria_xm_med"] = dict(t_B_gt_A=bool(c1), annR_per_dd_B_ge_A=bool(c2), fx_total_B_gt_A=bool(c3))
    res["machine_verdict"] = "支持" if (c1 and c2 and c3) else ("未確定" if c3 else "棄却")
    res["sec"] = round(time.time() - t0)
    json.dump(res, open(os.path.join(a.out, "result_q1027.json"), "w"), ensure_ascii=False, indent=1, default=str)
    for k in ("A", "B"):
        for col in ["R_duka", "R_xm_med", "R_xm_max"]:
            r = res[k][col]
            print(k, col, json.dumps({x: (round(r[x], 4) if isinstance(r[x], float) else r[x]) for x in ["n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "pos_years", "fx_n", "fx_total_R", "fx_mean_R", "nonfx_total_R"]}, ensure_ascii=False), flush=True)
    print("再現", res["reproduce_Q534_E1"], "| 日次差", json.dumps(res["daily_diff_B_minus_A"]), "| 判定", res["criteria_xm_med"], res["machine_verdict"], flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
