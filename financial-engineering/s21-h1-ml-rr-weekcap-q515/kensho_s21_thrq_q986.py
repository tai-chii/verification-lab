# -*- coding: utf-8 -*-
"""Q986: S21（H1・Q533 D2）の相対閾値の分位を 0.90 → 0.95・0.97・0.99 に上げると、XM の超過コスト後にプラスになるか。事前登録_q986.md。
使い方: python3 kensho_s21_thrq_q986.py --data DIR(H1 15 銘柄 parquet) --out DIR"""
import argparse, json, os, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21d_relthr_wf_q519 as Q
import kensho_s21f_newjpy_q524 as J
import kensho_s21_noweekend_q533 as Z
import kensho_s21_h4_q984 as H4

YEARS = H4.YEARS
QS = [0.90, 0.95, 0.97, 0.99]
T_LINE = 2.4


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True); t0 = time.time(); d1 = {}
    for s in K.SYMS:
        h1 = H4.load_cut(a.data, s)
        o1 = J.make(h1, s); R1, X1 = Z.labels_wk(o1["d"], s); d1[s] = dict(o1, R=R1, X=X1)
        print(f"  {s}: H1 {len(o1['d']):,} 本・最後 {o1['d']['time'].iloc[-1]} | {time.time()-t0:.0f}s", flush=True)
    TR = {q: [] for q in QS}; DY = {q: {"raw": [], "s": []} for q in QS}
    for Y in YEARS:
        t1 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1)
        m, ntr = Q.train_window(d1, s0, None, step=3)
        P = K.predict(m, d1, s0 - Q.WARM, s1); msg = []
        for q in QS:
            PP = J.apply_thr(d1, P, J.thr_series(d1, P, q=q), s0)
            tr = H4.stress(K.run_policy(d1, PP, 0.0).assign(fold=Y), d1, None)
            TR[q].append(tr); DY[q]["s"].append(Z.daily(tr, s0, s1)); DY[q]["raw"].append(Z.daily(tr.assign(R=tr["R_raw"]), s0, s1))
            msg.append(f"q{q} n={len(tr)} R={tr['R_raw'].mean():.4f} R_s={tr['R'].mean():.4f}")
        print(f"{Y}: 学習 {ntr:,} | " + " | ".join(msg) + f" | {time.time()-t1:.0f}s", flush=True)
    res = dict(qid="Q986", run_at=time.strftime("%Y-%m-%d %H:%M"), note="R 単位・WF 2014-10〜2023-09（9 年）・封印前で切った", E_G=H4.E_G, t_line=T_LINE)
    for q in QS:
        tr = pd.concat(TR[q]); tr.to_csv(os.path.join(a.out, f"trades_q986_q{int(q*100)}.csv"), index=False)
        ps = pd.concat(DY[q]["s"]).groupby(level=0).sum(); pr = pd.concat(DY[q]["raw"]).groupby(level=0).sum()
        res[f"q{int(q*100)}"] = dict(stressed=dict(**Z.stats(tr, ps, len(YEARS)), groups=H4.groups(tr)),
                                    raw=dict(**Z.stats(tr.assign(R=tr["R_raw"]), pr, len(YEARS)), groups=H4.groups(tr.assign(R=tr["R_raw"]))))
        for v in ["stressed", "raw"]:
            x = res[f"q{int(q*100)}"][v]
            print(f"q{q}", v, json.dumps({c: x[c] for c in ["n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "pos_years", "years_R", "groups"]}, ensure_ascii=False), flush=True)
    cand = [res[f"q{int(q*100)}"]["stressed"] for q in QS[1:]]
    sup = [c for c in cand if c["t"] >= T_LINE and c["mean_R"] > 0 and c["pos_years"] >= 6]
    res["verdict"] = "支持" if sup else ("未確定" if any(c["mean_R"] > 0 for c in cand) else "棄却")
    print("判定", res["verdict"], flush=True)
    json.dump(res, open(os.path.join(a.out, "result_q986.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
