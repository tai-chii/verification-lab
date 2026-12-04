# -*- coding: utf-8 -*-
"""Q988: S21 を D1・H4・H1・M15 で並べ、閾値の分位 0.99（副 0.90）に絞って同時に回す。XM の超過コスト後に H1 の 0.99 だけより良くなるか。事前登録_q988.md。
使い方: python3 kensho_s21_multitf_q988.py --data DIR(H1 15 銘柄) --m15 DIR(<sym>_M15.parquet) --out DIR"""
import argparse, gc, json, os, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21d_relthr_wf_q519 as Q
import kensho_s21f_newjpy_q524 as J
import kensho_s21_noweekend_q533 as Z
import kensho_s21_h4_q984 as H4
import kensho_s21_m15_q985 as M15

YEARS = H4.YEARS
QS = [0.90, 0.99]
T_LINE = 2.5
TFS = ["D1", "H4", "H1", "M15"]
STEP = {"D1": 1, "H4": 1, "H1": 3, "M15": 12}
BREAK = {"D1": 48, "H4": 24, "H1": 24, "M15": 24}


def to_d1(d):
    g = (d["time"] + H4.CUT).dt.floor("1D") - H4.CUT
    agg = {"open": "first", "high": "max", "low": "min", "close": "last",
           "ask_open": "first", "ask_high": "max", "ask_low": "min", "ask_close": "last", "volume": "sum"}
    h = d.assign(g=g).groupby("g").agg({**agg, "time": "max"}).rename(columns={"time": "last_h1"}).reset_index().rename(columns={"g": "time"})
    h["spr"] = (h["ask_close"] - h["close"]).clip(lower=0)
    return h


def build(tf, a):
    data = {}
    Z.BREAK_H = BREAK[tf]
    try:
        for s in K.SYMS:
            h1 = H4.load_cut(a.data, s)
            o1 = J.make(h1, s)
            if tf == "H1":
                o = o1
            elif tf == "H4":
                o = J.make(H4.to_h4(h1), s)
            elif tf == "D1":
                o = J.make(to_d1(h1), s)
            else:
                o = J.make(M15.load_m15(a.m15, s, h1), s)
            R, X = Z.labels_wk(o["d"], s); data[s] = dict(o, R=R, X=X)
            if tf in ("H4", "D1"):
                data[s]["D_H1"] = H4.d_h1_at(o1, o["d"]["last_h1"])
            elif tf == "M15":
                data[s]["D_H1"] = M15.d_h1_at(o1, o["d"]["time"] + pd.Timedelta(minutes=15))
    finally:
        Z.BREAK_H = 24
    return data


def stats_all(tr, p):
    return dict(**Z.stats(tr, p, len(YEARS)), groups=H4.groups(tr))


def main():
    ap = argparse.ArgumentParser()
    for x in ["data", "m15", "out"]:
        ap.add_argument(f"--{x}", required=True)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True); t0 = time.time()
    res = dict(qid="Q988", run_at=time.strftime("%Y-%m-%d %H:%M"), note="R 単位・WF 2014-10〜2023-09（9 年）・封印前で切った", E_G=H4.E_G, t_line=T_LINE)
    DAILY = {}; TRADES = {}
    for tf in TFS:
        data = build(tf, a); rk = None if tf == "H1" else "D_H1"
        print(f"[{tf}] 準備 済 {sum(len(o['time']) for o in data.values()):,} 本 | {time.time()-t0:.0f}s", flush=True)
        TR = {q: [] for q in QS}; DY = {q: {"raw": [], "s": []} for q in QS}
        for Y in YEARS:
            t1 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1)
            m, ntr = Q.train_window(data, s0, None, step=STEP[tf])
            P = K.predict(m, data, s0 - Q.WARM, s1); msg = []
            for q in QS:
                PP = J.apply_thr(data, P, J.thr_series(data, P, q=q), s0)
                tr = H4.stress(K.run_policy(data, PP, 0.0).assign(fold=Y, tf=tf), data, rk)
                TR[q].append(tr); DY[q]["s"].append(Z.daily(tr, s0, s1)); DY[q]["raw"].append(Z.daily(tr.assign(R=tr["R_raw"]), s0, s1))
                msg.append(f"q{q} n={len(tr)} R={tr['R_raw'].mean() if len(tr) else float('nan'):.4f} R_s={tr['R'].mean() if len(tr) else float('nan'):.4f}")
            print(f"[{tf}] {Y}: 学習 {ntr:,} | " + " | ".join(msg) + f" | {time.time()-t1:.0f}s", flush=True)
        for q in QS:
            tag = f"{tf}_q{int(q*100)}"
            tr = pd.concat(TR[q]); tr.to_csv(os.path.join(a.out, f"trades_q988_{tag}.csv"), index=False)
            ps = pd.concat(DY[q]["s"]).groupby(level=0).sum(); pr = pd.concat(DY[q]["raw"]).groupby(level=0).sum()
            res[tag] = dict(stressed=stats_all(tr, ps), raw=stats_all(tr.assign(R=tr["R_raw"]), pr))
            DAILY[tag] = ps; TRADES[tag] = tr
            x = res[tag]["stressed"]; y = res[tag]["raw"]
            print(tag, "後", json.dumps({c: x[c] for c in ["n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "pos_years", "groups"]}, ensure_ascii=False),
                  "| 前", json.dumps({c: y[c] for c in ["mean_R", "t", "annual_R_per_dd"]}), flush=True)
        del data; gc.collect()
    # 合成（0.99 の 4 本・副で 0.90 の 4 本）
    for q in QS:
        keys = [f"{tf}_q{int(q*100)}" for tf in TFS]
        D = pd.concat([DAILY[k].rename(k) for k in keys], axis=1).fillna(0.0)
        tot = D.sum(1); tr = pd.concat([TRADES[k] for k in keys])
        yrs = {int(Y): round(float(g["R"].sum()), 1) for Y, g in tr.groupby("fold")}
        dd = K.maxdd(tot.to_numpy())
        res[f"combo_q{int(q*100)}"] = dict(n=int(len(tr)), t=K.tstat(tot), total_R=float(tot.sum()), max_dd_R=float(dd),
                                          annual_R_per_dd=float(tot.sum() / len(YEARS) / -dd) if dd < 0 else None,
                                          pos_years=sum(1 for v in yrs.values() if v > 0), years_R=yrs,
                                          corr=D.corr().round(3).to_dict())
        print(f"合成 q{q}", json.dumps({k: v for k, v in res[f'combo_q{int(q*100)}'].items() if k != 'corr'}, ensure_ascii=False), flush=True)
        print("  日次の相関", json.dumps(res[f"combo_q{int(q*100)}"]["corr"], ensure_ascii=False), flush=True)
    # 同じ銘柄を別の足で同時に持った数（0.99）
    T99 = pd.concat([TRADES[f"{tf}_q99"] for tf in TFS])
    T99["entry"] = pd.to_datetime(T99["entry"], utc=True); T99["exit"] = pd.to_datetime(T99["exit"], utc=True)
    ov = 0
    for s, g in T99.groupby("sym"):
        g = g.sort_values("entry"); e = g["entry"].to_numpy(); x = g["exit"].to_numpy(); f = g["tf"].to_numpy()
        for i in range(len(g)):
            j = i + 1
            while j < len(g) and e[j] < x[i]:
                ov += f[j] != f[i]; j += 1
    res["overlap_same_sym_diff_tf_q99"] = int(ov)
    C = res["combo_q99"]; H = res["H1_q99"]["stressed"]
    sup = C["t"] >= T_LINE and (C["annual_R_per_dd"] or -9) > H["annual_R_per_dd"] and C["pos_years"] >= 6
    better = (C["annual_R_per_dd"] or -9) > H["annual_R_per_dd"]
    res["verdict"] = "支持（並行を推す）" if sup else ("未確定" if better else "棄却")
    res["single_tf_support"] = {tf: (res[f"{tf}_q99"]["stressed"]["t"] >= T_LINE and res[f"{tf}_q99"]["stressed"]["mean_R"] > 0) for tf in ["D1", "H4", "M15"]}
    print("判定", res["verdict"], "| 足ごと", res["single_tf_support"], "| 重なり", ov, flush=True)
    json.dump(res, open(os.path.join(a.out, "result_q988.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
