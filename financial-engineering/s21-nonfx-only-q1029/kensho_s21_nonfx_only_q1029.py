# -*- coding: utf-8 -*-
"""Q1029: S21（Q534 E1）から通貨を外し、指数 4 本と金だけで売買する版は、XM のコストで今の版より良く、単独でも勝てるか。
事前登録_q1029.md（変更しない）。
【出典】2026-12-17 対話・taichi「通貨を外して指数と金だけの版を検証に予約して」「今すぐ検証して」。Q1027・Q1028 の結果。
【データ】Dukascopy H1 15 銘柄（作業層/大容量/market_data/H1）。WF 2014-10〜2025-09。最終 1 年は使わない。
　コスト表: ../s21-rollover-fx-q1027/results/cost_table_q1027.csv（XM 標準）・../s21-xmcost-gap-q1028/results/cost_table_kiwami_q1028.csv（KIWAMI 極）。
【判定（事前固定）】主＝C1・XM 標準の中央値: 支持＝t_C1 > t_A かつ 年R÷最大下落 C1 ≥ A かつ t_C1 ≥ 2.0。未確定＝前の 2 つだけ。棄却＝それ以外。
【試行】3（C1・C2・C3）。【捨てた案の数】1。【知識の締め切り】Opus 2026-06。【委託】なし。
使い方: venv_forward の python で  python kensho_s21_nonfx_only_q1029.py --data <market_data/H1> [--out results]"""
import argparse, json, os, sys, time
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
FE = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(FE, "s21-h1-ml-rr-weekcap-q515")); sys.path.insert(0, os.path.join(FE, "s21-rollover-fx-q1027"))
sys.path.insert(2, os.path.join(HERE, "..", "..", "..", "_データ", "fetch"))
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21d_relthr_wf_q519 as Q
import kensho_s21f_newjpy_q524 as J
import kensho_s21_noweekend_q533 as Z
import kensho_s21_reopen_q534 as E
import kensho_s21_rollover_fx_q1027 as Q27

QID = "Q1029"
YEARS = Q27.YEARS
NONFX = [s for s in J.SYMS15 if K.CLASS[s] != 0]
CT_XM = os.path.join(FE, "s21-rollover-fx-q1027", "results", "cost_table_q1027.csv")
CT_KW = os.path.join(FE, "s21-xmcost-gap-q1028", "results", "cost_table_kiwami_q1028.csv")


def only(PP, syms):
    return {s: PP[s] for s in syms if s in PP}


def costs(tr, data, ctx, ckw):
    tr = Q27.add_costs(tr, data, ctx)  # R_duka・R_xm_med・R_xm_max・fx・ent_h・px・D
    em = ckw.set_index(["sym", "h"])["extra_med_bp"]
    tr["R_kiwami"] = tr["R_duka"] - em.reindex(list(zip(tr["sym"], tr["ent_h"]))).to_numpy() * tr["px"] / 1e4 / tr["D"]
    tr["side"] = np.where(tr["a"] < 3, "買い", "売り")
    tr["R_long_duka"] = [float(data[s]["R"][i, a % 3]) for s, i, a in zip(tr["sym"], tr["i"], tr["a"])]  # 同じ入る足・同じ RR でいつも買った場合
    return tr


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--out", default=os.path.join(HERE, "results")); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True); t0 = time.time()
    ctx, ckw = pd.read_csv(CT_XM), pd.read_csv(CT_KW)
    dataw = {}
    for s in J.SYMS15:
        o = J.make(K.load(a.data, s), s); Rw, Xw = Z.labels_wk(o["d"], s)
        dataw[s] = dict(o, R=Rw, X=Xw, _sr=E.since_reopen(o["d"]))
    datan = only(dataw, NONFX)
    print(f"データ準備 済 {time.time()-t0:.0f}s  指数と金: {NONFX}", flush=True)
    TR = {k: [] for k in ("A", "C1", "C2", "C3")}
    for Y in YEARS:
        t1 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1)
        mw, _ = Q.train_window(dataw, s0, None)
        Pw = K.predict(mw, dataw, s0 - Q.WARM, s1)
        PA = E.block(J.apply_thr(dataw, Pw, J.thr_series(dataw, Pw), s0), dataw, 1)
        Pn = only(Pw, NONFX)
        PC2 = E.block(J.apply_thr(datan, Pn, J.thr_series(datan, Pn), s0), datan, 1)
        mn, _ = Q.train_window(datan, s0, None)
        Pn3 = K.predict(mn, datan, s0 - Q.WARM, s1)
        PC3 = E.block(J.apply_thr(datan, Pn3, J.thr_series(datan, Pn3), s0), datan, 1)
        for k, (d, P) in dict(A=(dataw, PA), C1=(datan, only(PA, NONFX)), C2=(datan, PC2), C3=(datan, PC3)).items():
            TR[k].append(K.run_policy(d, P, 0.0).assign(fold=Y))
        print(f"{Y}: " + " | ".join(f"{k} n={len(v[-1])} sum={v[-1]['R'].sum():.0f}" for k, v in TR.items()) + f" | {time.time()-t1:.0f}s", flush=True)
    res = dict(qid=QID, run_at=time.strftime("%Y-%m-%d %H:%M"), nonfx=NONFX, note="R 単位・H1・WF 2014-10〜2025-09・Q534 E1")
    T, P = {}, {}
    for k in TR:
        tr = costs(pd.concat(TR[k], ignore_index=True), dataw, ctx, ckw); T[k] = tr
        tr.to_csv(os.path.join(a.out, f"trades_q1029_{k}.csv"), index=False)
        res[k] = {}
        for col in ("R_duka", "R_xm_med", "R_kiwami", "R_long_duka"):
            st, p = Q27.summarize(tr, None, col); res[k][col] = st; P[(k, col)] = p
        nf = tr[~tr["fx"]]
        res[k]["by_sym"] = nf.groupby("sym").agg(n=("R", "size"), duka=("R_duka", "sum"), xm=("R_xm_med", "sum"), kiwami=("R_kiwami", "sum")).round(1).reset_index().to_dict("records")  # 2026-12-17: 初回は列が組で JSON に書けず止まった（計算は同じ）
        res[k]["by_side"] = nf.groupby("side").agg(n=("R", "size"), duka=("R_duka", "mean"), xm=("R_xm_med", "mean"), kiwami=("R_kiwami", "mean")).round(4).reset_index().to_dict("records")
    res["reproduce_Q1027_A"] = dict(n=res["A"]["R_duka"]["n"], total_R=round(res["A"]["R_duka"]["total_R"], 1), ok=bool(res["A"]["R_duka"]["n"] == 28888))
    res["C1_equals_A_nonfx"] = bool(len(T["C1"]) == int((~T["A"]["fx"]).sum()) and abs(T["C1"]["R"].sum() - T["A"].loc[~T["A"]["fx"], "R"].sum()) < 1e-6)
    res["daily_diff_vs_A"] = {}
    for k in ("C1", "C2", "C3"):
        res["daily_diff_vs_A"][k] = {}
        for col in ("R_duka", "R_xm_med", "R_kiwami"):
            j = pd.concat([P[("A", col)].rename("A"), P[(k, col)].rename("C")], axis=1).fillna(0.0)
            res["daily_diff_vs_A"][k][col] = K.tstat((j["C"] - j["A"]).to_numpy())
    A_, C_ = res["A"]["R_xm_med"], res["C1"]["R_xm_med"]
    c1, c2, c3 = C_["t"] > A_["t"], C_["annual_R_per_dd"] >= A_["annual_R_per_dd"], C_["t"] >= 2.0
    res["criteria_C1_xm_med"] = dict(t_C1_gt_A=bool(c1), annR_per_dd_C1_ge_A=bool(c2), t_C1_ge_2=bool(c3))
    res["machine_verdict"] = "支持" if (c1 and c2 and c3) else ("未確定" if (c1 and c2) else "棄却")
    res["secondary_note"] = {k: bool(res[k]["R_xm_med"]["t"] >= C_["t"] + 0.5) for k in ("C2", "C3")}
    res["sec"] = round(time.time() - t0)
    json.dump(res, open(os.path.join(a.out, "result_q1029.json"), "w"), ensure_ascii=False, indent=1, default=str)
    keys = ["n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "pos_years", "fx_n", "nonfx_total_R"]
    for k in TR:
        for col in ("R_duka", "R_xm_med", "R_kiwami", "R_long_duka"):
            r = res[k][col]; print(k, col, json.dumps({x: (round(r[x], 4) if isinstance(r[x], float) else r[x]) for x in keys}, ensure_ascii=False), flush=True)
        print(k, "年", res[k]["R_xm_med"]["years_R"], "| 売買の向き", res[k]["by_side"], flush=True)
    print("再現", res["reproduce_Q1027_A"], "C1=A の指数と金", res["C1_equals_A_nonfx"], "| 日次差 t", json.dumps(res["daily_diff_vs_A"]), flush=True)
    print("判定", res["criteria_C1_xm_med"], res["machine_verdict"], "| 参考", res["secondary_note"], "| done", res["sec"], "s", flush=True)


if __name__ == "__main__":
    main()
