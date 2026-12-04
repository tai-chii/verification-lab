# -*- coding: utf-8 -*-
"""Q990: S21 を H2（Dukascopy の H1 を 22:00 UTC 区切りで 2 本ずつ集約）で回し、分位 0.90／0.99 で XM の超過コスト後に H1 の 0.99 を上回るか。事前登録_q990.md。
使い方: python3 kensho_s21_h2_q990.py --data DIR(H1 15 銘柄) --h1q99 results/trades_q988_H1_q99.csv --out DIR"""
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
QS = [0.90, 0.99]
T_LINE = 2.2
H1Q99_RDD = 0.22


def to_h2(d):
    g = (d["time"] + H4.CUT).dt.floor("2h") - H4.CUT
    agg = {"open": "first", "high": "max", "low": "min", "close": "last",
           "ask_open": "first", "ask_high": "max", "ask_low": "min", "ask_close": "last", "volume": "sum"}
    h = d.assign(g=g).groupby("g").agg({**agg, "time": "max"}).rename(columns={"time": "last_h1"}).reset_index().rename(columns={"g": "time"})
    h["spr"] = (h["ask_close"] - h["close"]).clip(lower=0)
    return h


def main():
    ap = argparse.ArgumentParser()
    for x in ["data", "h1q99", "out"]:
        ap.add_argument(f"--{x}", required=True)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True); t0 = time.time(); dm = {}
    for s in K.SYMS:
        h1 = H4.load_cut(a.data, s); o1 = J.make(h1, s)
        o = J.make(to_h2(h1), s); R, X = Z.labels_wk(o["d"], s); dm[s] = dict(o, R=R, X=X)
        dm[s]["D_H1"] = H4.d_h1_at(o1, o["d"]["last_h1"])
        print(f"  {s}: H2 {len(o['d']):,} 本・D_H1/D 中央 {np.nanmedian(dm[s]['D_H1'] / dm[s]['D']):.3f}・最後 {o['d']['time'].iloc[-1]} | {time.time()-t0:.0f}s", flush=True)
    TR = {q: [] for q in QS}; DY = {q: {"raw": [], "s": []} for q in QS}
    for Y in YEARS:
        t1 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1)
        m, ntr = Q.train_window(dm, s0, None, step=2)
        P = K.predict(m, dm, s0 - Q.WARM, s1); msg = []
        for q in QS:
            PP = J.apply_thr(dm, P, J.thr_series(dm, P, q=q), s0)
            tr = H4.stress(K.run_policy(dm, PP, 0.0).assign(fold=Y), dm, "D_H1")
            TR[q].append(tr); DY[q]["s"].append(Z.daily(tr, s0, s1)); DY[q]["raw"].append(Z.daily(tr.assign(R=tr["R_raw"]), s0, s1))
            msg.append(f"q{q} n={len(tr)} R={tr['R_raw'].mean():.4f} R_s={tr['R'].mean():.4f}")
        print(f"{Y}: 学習 {ntr:,} | " + " | ".join(msg) + f" | {time.time()-t1:.0f}s", flush=True)
    res = dict(qid="Q990", run_at=time.strftime("%Y-%m-%d %H:%M"), note="R 単位・WF 2014-10〜2023-09（9 年）・封印前で切った・H2 は Dukascopy の H1 を集約", E_G=H4.E_G, t_line=T_LINE)
    th = pd.read_csv(a.h1q99, parse_dates=["exit"])
    ph = pd.concat([K.daily(g, W.TS(Y), W.TS(Y + 1), 1.0) for Y, g in th.groupby("fold")])
    for q in QS:
        tag = f"q{int(q*100)}"
        tr = pd.concat(TR[q]); tr.to_csv(os.path.join(a.out, f"trades_q990_H2_{tag}.csv"), index=False)
        ps = pd.concat(DY[q]["s"]).groupby(level=0).sum(); pr = pd.concat(DY[q]["raw"]).groupby(level=0).sum()
        res[tag] = dict(stressed=dict(**Z.stats(tr, ps, len(YEARS)), groups=H4.groups(tr)),
                        raw=dict(**Z.stats(tr.assign(R=tr["R_raw"]), pr, len(YEARS)), groups=H4.groups(tr.assign(R=tr["R_raw"]))),
                        mean_ratio=float(tr["ratio"].mean()), corr_with_H1q99=float(pd.concat([ps, ph], axis=1).fillna(0).corr().iloc[0, 1]))
        x = res[tag]["stressed"]; y = res[tag]["raw"]
        print(tag, "後", json.dumps({c: x[c] for c in ["n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "pos_years", "years_R", "groups"]}, ensure_ascii=False),
              "| 前", json.dumps({c: y[c] for c in ["mean_R", "t", "annual_R_per_dd", "groups"]}, ensure_ascii=False), "| 倍率", round(res[tag]["mean_ratio"], 3), "| H1q99 との相関", round(res[tag]["corr_with_H1q99"], 3), flush=True)
    c = [res[f"q{int(q*100)}"]["stressed"] for q in QS]
    sup = any(x["t"] >= T_LINE and x["mean_R"] > 0 and x["annual_R_per_dd"] > H1Q99_RDD for x in c)
    res["verdict"] = "支持" if sup else ("未確定" if any(x["mean_R"] > 0 for x in c) else "棄却")
    print("判定", res["verdict"], flush=True)
    json.dump(res, open(os.path.join(a.out, "result_q990.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
