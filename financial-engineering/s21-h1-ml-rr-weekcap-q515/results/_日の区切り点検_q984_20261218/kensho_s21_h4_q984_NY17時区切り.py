# -*- coding: utf-8 -*-
"""Q984: S21（Q533 D2）を H4 にすると、XM の実測の超過コストを足した後で H1 を上回るか。事前登録_q984.md。
使い方: python3 kensho_s21_h4_q984.py --data DIR(H1 15 銘柄 parquet) --out DIR"""
import argparse, json, os, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, "/Users/goyataichi/ワークスペース/検証/verification-lab/financial-engineering/s21-h1-ml-rr-weekcap-q515")
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21d_relthr_wf_q519 as Q
import kensho_s21f_newjpy_q524 as J
import kensho_s21_noweekend_q533 as Z

SEAL = pd.Timestamp("2024-07-01", tz="UTC")       # 封印の始まり。これより後の足は読まない
YEARS = list(range(2014, 2023))                     # 評価 2014-10〜2023-09 の 9 年
CUT = pd.Timedelta(hours=2)                         # 22:00 UTC 区切り（Q521 と同じ）
FX = K.SYMS[:10]
E_G = {"FX": 0.117, "IG": 0.027}                    # XM の超過コスト（H1 の R・2026-12-05 の予行）


def load_cut(data_dir, s):
    d = K.load(data_dir, s)
    return d[d["time"] < SEAL].reset_index(drop=True)


def _nycut(t, freq):   # 確かめ（2026-12-18）: 区切りを NY の壁時計 17:00 起点に（夏冬とも）
    import numpy as _np
    loc = t.dt.tz_convert("America/New_York").dt.tz_localize(None)
    g = (loc + pd.Timedelta(hours=7)).dt.floor(freq) - pd.Timedelta(hours=7)
    return g.dt.tz_localize("America/New_York", ambiguous=_np.ones(len(g), bool), nonexistent="shift_forward").dt.tz_convert("UTC")


def to_h4(d):
    g = _nycut(d["time"], "4h")
    agg = {"open": "first", "high": "max", "low": "min", "close": "last",
           "ask_open": "first", "ask_high": "max", "ask_low": "min", "ask_close": "last", "volume": "sum"}
    h = d.assign(g=g).groupby("g").agg({**agg, "time": "max"}).rename(columns={"time": "last_h1"})
    h = h.reset_index().rename(columns={"g": "time"})
    h["spr"] = (h["ask_close"] - h["close"]).clip(lower=0)
    return h


def d_h1_at(o1, last_h1):
    """H4 の判断の足の最後の H1 足の D（H1 の判断と同じ時刻に確定している D）。"""
    s = pd.Series(o1["D"], index=o1["time"].to_numpy())
    s = s[~s.index.duplicated()]
    return s.reindex(pd.DatetimeIndex(last_h1)).to_numpy()


def stress(tr, data, ratio_key):
    e = np.where(tr["sym"].isin(FX), E_G["FX"], E_G["IG"])
    if ratio_key is None:
        ratio = np.ones(len(tr))
    else:
        ratio = np.array([data[s][ratio_key][i] / data[s]["D"][i] for s, i in zip(tr["sym"], tr["i"])])
    return tr.assign(ratio=ratio, R_raw=tr["R"], R=tr["R"] - e * ratio)


def groups(tr):
    g = np.where(tr["sym"].isin(FX), "FX", "指数と金")
    return {k: dict(n=int(len(x)), mean_R=round(float(x.mean()), 4)) for k, x in tr.groupby(g)["R"]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True); t0 = time.time()
    d1, d4 = {}, {}
    for s in K.SYMS:
        h1 = load_cut(a.data, s)
        o1 = J.make(h1, s); R1, X1 = Z.labels_wk(o1["d"], s); d1[s] = dict(o1, R=R1, X=X1)
        o4 = J.make(to_h4(h1), s); R4, X4 = Z.labels_wk(o4["d"], s); d4[s] = dict(o4, R=R4, X=X4)
        d4[s]["D_H1"] = d_h1_at(o1, o4["d"]["last_h1"])
        print(f"  {s}: H1 {len(o1['d']):,} 本・H4 {len(o4['d']):,} 本・D_H1/D_H4 中央 {np.nanmedian(d4[s]['D_H1'] / d4[s]['D']):.3f}"
              f"・最後 {o1['d']['time'].iloc[-1]} | {time.time()-t0:.0f}s", flush=True)
    TR = {"H1": [], "H4": []}; DY = {k: {"raw": [], "s": []} for k in TR}
    for Y in YEARS:
        t1 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1); msg = []
        for k, data, step, rk in [("H1", d1, 3, None), ("H4", d4, 1, "D_H1")]:
            m, ntr = Q.train_window(data, s0, None, step=step)
            P = K.predict(m, data, s0 - Q.WARM, s1); PP = J.apply_thr(data, P, J.thr_series(data, P), s0)
            tr = stress(K.run_policy(data, PP, 0.0).assign(fold=Y), data, rk)
            TR[k].append(tr); DY[k]["s"].append(Z.daily(tr, s0, s1)); DY[k]["raw"].append(Z.daily(tr.assign(R=tr["R_raw"]), s0, s1))
            msg.append(f"{k} 学習 {ntr:,} n={len(tr)} R={tr['R_raw'].mean():.4f} R_s={tr['R'].mean():.4f}")
        print(f"{Y}: " + " | ".join(msg) + f" | {time.time()-t1:.0f}s", flush=True)
    res = dict(qid="Q984", run_at=time.strftime("%Y-%m-%d %H:%M"), note="R 単位・WF 2014-10〜2023-09（9 年）・封印前で切った", E_G=E_G)
    for k in TR:
        tr = pd.concat(TR[k]); tr.to_csv(os.path.join(a.out, f"trades_q984_{k}.csv"), index=False)
        ps = pd.concat(DY[k]["s"]).groupby(level=0).sum(); pr = pd.concat(DY[k]["raw"]).groupby(level=0).sum()
        res[k] = dict(stressed=dict(**Z.stats(tr, ps, len(YEARS)), groups=groups(tr)),
                      raw=dict(**Z.stats(tr.assign(R=tr["R_raw"]), pr, len(YEARS)), groups=groups(tr.assign(R=tr["R_raw"]))),
                      mean_ratio=float(tr["ratio"].mean()))
        for v in ["stressed", "raw"]:
            x = res[k][v]; print(k, v, json.dumps({c: x[c] for c in ["n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "pos_years", "mean_hold_h", "groups"]}, ensure_ascii=False), flush=True)
    A, B = res["H1"]["stressed"], res["H4"]["stressed"]
    sup = B["t"] >= 2 and B["annual_R_per_dd"] > A["annual_R_per_dd"] and B["mean_R"] > A["mean_R"]
    rej = B["t"] < 2 or (B["annual_R_per_dd"] <= A["annual_R_per_dd"] and B["mean_R"] <= A["mean_R"])
    res["verdict"] = "支持（H4 を推す）" if sup else ("棄却" if rej else "未確定")
    print("判定", res["verdict"], flush=True)
    json.dump(res, open(os.path.join(a.out, "result_q984.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
