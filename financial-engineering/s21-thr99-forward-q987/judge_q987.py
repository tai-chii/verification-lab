# -*- coding: utf-8 -*-
"""Q987: S21 の閾値を 0.99 にした版の前向き判定（予約）。事前登録_q987.md。
記録と同じ計算（トレード/forward/S21/forward_s21.py の run）を、閾値の分位だけ変えて仮想に回す。bot・記録・凍結は変えない。
使い方: python3 judge_q987.py [--end ISO] [--e-fx 0.117 --e-ig 0.027] [--out DIR]
  --end を省くと今日まで（予行）。E は判定の日に judge_s21_6m.py --preview --out で測った値を渡す"""
import argparse, functools, json, os, sys, time
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.abspath(os.path.join(HERE, "..", "..", ".."))                   # 検証/
sys.path.insert(0, os.path.join(WS, "トレード", "forward", "S21")); sys.path.insert(0, os.path.join(WS, "トレード", "forward"))
import common as C                                                            # noqa: E402
import forward_s21 as FS                                                      # noqa: E402
import kensho_s21_h1_ml_rr_q515 as K                                          # noqa: E402

FX = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDJPY", "USDCHF", "USDCAD", "EURJPY", "GBPJPY", "EURGBP", "AUDJPY", "CADJPY", "CHFJPY", "NZDJPY"]
ORIG = FS.J.thr_series


def run_q(q, h1, start, end):
    FS.J.thr_series = functools.partial(ORIG, q=q)
    try:
        tr, data_end = FS.run(h1, start, end)
    finally:
        FS.J.thr_series = ORIG
    return tr, data_end


def summarize(tr, start, end, efx, eig):
    cl = tr[tr["status"] == "closed"].copy() if len(tr) else tr
    if not len(cl):
        return dict(n=0)
    cl["R_s"] = cl["R"] - np.where(cl["sym"].isin(FX), efx, eig)
    cl["exit"] = pd.to_datetime(cl["exit"], utc=True)
    p = K.daily(cl.assign(R=cl["R_s"]), start, end, 1.0)
    cum = cl.sort_values("exit")["R_s"].cumsum(); dd = float((cum - cum.cummax().clip(lower=0)).min())
    days = (end - start).total_seconds() / 86400
    g = {k: dict(n=int(len(x)), mean_R_s=round(float(x.mean()), 4)) for k, x in cl.groupby(np.where(cl["sym"].isin(FX), "FX", "指数と金"))["R_s"]}
    return dict(n=int(len(cl)), mean_R=float(cl["R"].mean()), mean_R_s=float(cl["R_s"].mean()), t=K.tstat(p), total_R_s=float(cl["R_s"].sum()),
                max_dd_R_s=dd, annual_R_s_per_dd=float(cl["R_s"].sum() * 365 / days / -dd) if dd < 0 else None, groups=g)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--h1", default=os.path.join(C.FWD_DATA, "H1")); ap.add_argument("--end", default=None)
    ap.add_argument("--e-fx", type=float, default=0.117); ap.add_argument("--e-ig", type=float, default=0.027)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    start = pd.Timestamp(C.FORWARD_START); end = pd.Timestamp(a.end) if a.end else pd.Timestamp.now(tz="UTC").floor("h")
    res = dict(qid="Q987", run_at=time.strftime("%Y-%m-%d %H:%M"), start=str(start), end=str(end), E=dict(FX=a.e_fx, 指数と金=a.e_ig),
               preview=a.end is None)
    for q in [0.90, 0.99]:
        tr, data_end = run_q(q, a.h1, start, end)
        tag = f"q{int(q * 100)}"; tr.to_csv(os.path.join(a.out, f"trades_q987_{tag}_{end:%Y%m%d}.csv"), index=False)
        res[tag] = summarize(tr, start, min(end, data_end) if data_end is not None else end, a.e_fx, a.e_ig)
        res["data_end"] = str(data_end)
    x = res["q99"]
    res["verdict"] = ("測れない" if not x.get("n") else ("支持" if x["mean_R_s"] > 0 and x["t"] >= 2 else ("未確定" if x["mean_R_s"] > 0 else "棄却")))
    if res["preview"]:
        res["verdict"] = "（予行）" + res["verdict"]
    json.dump(res, open(os.path.join(a.out, f"result_q987_{end:%Y%m%d}.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
