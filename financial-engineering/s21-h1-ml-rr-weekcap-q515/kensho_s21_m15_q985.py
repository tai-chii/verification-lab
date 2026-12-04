# -*- coding: utf-8 -*-
"""Q985: S21（Q533 D2）を M15（HistData・15 銘柄）にすると、XM の実測の超過コストを足した後で H1 を上回るか。事前登録_q985.md。
使い方: python3 kensho_s21_m15_q985.py --data DIR(H1 15 銘柄 parquet) --m15 DIR(<sym>_M15.parquet) --out DIR"""
import argparse, json, os, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21d_relthr_wf_q519 as Q
import kensho_s21f_newjpy_q524 as J
import kensho_s21_noweekend_q533 as Z
import kensho_s21_h4_q984 as H4

SEAL = H4.SEAL
YEARS = H4.YEARS
MIN_N = 3


def load_m15(m15_dir, s, h1):
    m = pd.read_parquet(os.path.join(m15_dir, f"{s}_M15.parquet"))  # 封印済み: 下の行で time < 2024-07-01 に切る
    m = m[(m["time"] < SEAL) & (m["n_min"] >= MIN_N)].sort_values("time").reset_index(drop=True)
    m["time"] = m["time"].astype("datetime64[ns, UTC]")
    sp = pd.DataFrame({"h": h1["time"].astype("datetime64[ns, UTC]"), "spr_h1": h1["spr"].to_numpy()})
    m["h"] = m["time"].dt.floor("h")
    m = pd.merge_asof(m, sp, on="h", direction="backward").drop(columns="h")
    m["spr_h1"] = m["spr_h1"].bfill()
    for c in ["open", "high", "low", "close"]:
        m[f"ask_{c}"] = m[c] + m["spr_h1"]
    m["volume"] = m["n_min"].astype(float)
    m["spr"] = m["spr_h1"]
    return m.drop(columns=["spr_h1", "n_min"])


def d_h1_at(o1, t_dec):
    """判断の時刻 t_dec までに確定した最後の H1 足の D（H1 の足の終わり＝time+1h ≤ t_dec）。"""
    end = (o1["time"] + pd.Timedelta(hours=1)).astype("datetime64[ns, UTC]").reset_index(drop=True)
    s = pd.DataFrame({"end": end, "D": o1["D"]}).drop_duplicates("end").sort_values("end")
    q = pd.DataFrame({"t": pd.Series(t_dec).astype("datetime64[ns, UTC]").reset_index(drop=True), "k": np.arange(len(t_dec))}).sort_values("t")
    m = pd.merge_asof(q, s, left_on="t", right_on="end", direction="backward").sort_values("k")
    return m["D"].to_numpy()


def main():
    ap = argparse.ArgumentParser()
    for x in ["data", "m15", "out"]:
        ap.add_argument(f"--{x}", required=True)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True); t0 = time.time()
    d1, dm = {}, {}
    for s in K.SYMS:
        h1 = H4.load_cut(a.data, s)
        o1 = J.make(h1, s); R1, X1 = Z.labels_wk(o1["d"], s); d1[s] = dict(o1, R=R1, X=X1)
        om = J.make(load_m15(a.m15, s, h1), s); Rm, Xm = Z.labels_wk(om["d"], s); dm[s] = dict(om, R=Rm, X=Xm)
        dm[s]["D_H1"] = d_h1_at(o1, om["d"]["time"] + pd.Timedelta(minutes=15))
        print(f"  {s}: H1 {len(o1['d']):,} 本・M15 {len(om['d']):,} 本・D_H1/D_M15 中央 {np.nanmedian(dm[s]['D_H1'] / dm[s]['D']):.3f}"
              f"・M15 の最後 {om['d']['time'].iloc[-1]} | {time.time()-t0:.0f}s", flush=True)
    TR = {"H1": [], "M15": []}; DY = {k: {"raw": [], "s": []} for k in TR}
    for Y in YEARS:
        t1 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1); msg = []
        for k, data, step, rk in [("H1", d1, 3, None), ("M15", dm, 12, "D_H1")]:
            m, ntr = Q.train_window(data, s0, None, step=step)
            P = K.predict(m, data, s0 - Q.WARM, s1); PP = J.apply_thr(data, P, J.thr_series(data, P), s0)
            tr = H4.stress(K.run_policy(data, PP, 0.0).assign(fold=Y), data, rk)
            TR[k].append(tr); DY[k]["s"].append(Z.daily(tr, s0, s1)); DY[k]["raw"].append(Z.daily(tr.assign(R=tr["R_raw"]), s0, s1))
            msg.append(f"{k} 学習 {ntr:,} n={len(tr)} R={tr['R_raw'].mean():.4f} R_s={tr['R'].mean():.4f}")
        print(f"{Y}: " + " | ".join(msg) + f" | {time.time()-t1:.0f}s", flush=True)
    res = dict(qid="Q985", run_at=time.strftime("%Y-%m-%d %H:%M"), note="R 単位・WF 2014-10〜2023-09（9 年）・封印前で切った・M15 は HistData", E_G=H4.E_G)
    for k in TR:
        tr = pd.concat(TR[k]); tr.to_csv(os.path.join(a.out, f"trades_q985_{k}.csv"), index=False)
        ps = pd.concat(DY[k]["s"]).groupby(level=0).sum(); pr = pd.concat(DY[k]["raw"]).groupby(level=0).sum()
        res[k] = dict(stressed=dict(**Z.stats(tr, ps, len(YEARS)), groups=H4.groups(tr)),
                      raw=dict(**Z.stats(tr.assign(R=tr["R_raw"]), pr, len(YEARS)), groups=H4.groups(tr.assign(R=tr["R_raw"]))),
                      mean_ratio=float(tr["ratio"].mean()))
        for v in ["stressed", "raw"]:
            x = res[k][v]; print(k, v, json.dumps({c: x[c] for c in ["n", "mean_R", "t", "total_R", "max_dd_R", "annual_R_per_dd", "pos_years", "mean_hold_h", "groups"]}, ensure_ascii=False), flush=True)
    A, B = res["H1"]["stressed"], res["M15"]["stressed"]
    sup = B["t"] >= 2 and B["annual_R_per_dd"] > A["annual_R_per_dd"] and B["mean_R"] > A["mean_R"]
    rej = B["t"] < 2 or (B["annual_R_per_dd"] <= A["annual_R_per_dd"] and B["mean_R"] <= A["mean_R"])
    res["verdict"] = "支持（M15 を推す）" if sup else ("棄却" if rej else "未確定")
    print("判定", res["verdict"], flush=True)
    json.dump(res, open(os.path.join(a.out, "result_q985.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
