# -*- coding: utf-8 -*-
"""記述（新しい検定ではない・関門に使わない）: 2026-11-17 時点で記録中の bot 全部の検証期間の日次損益をそろえ、
等リスクの合成のシャープと相関を出す。目標（合成 Sharpe 2・bot要件 2）までの距離を見るため。
系列: S17b・S21・S23 は survivors_daily_eqrisk.csv の元の系列を run_survivors.py と同じ作り方で、
S68 は Q739（開発）＋Q740（封印・TradFi 除外を直した版）の main_net、
S34 は crypto-carry-q598 の B1（開発）＋Q599（封印）、
S30 は jp-us-ml-xsec-q582 の日本 ls（開発）＋Q583（封印）、
S44 は s44-fx-h1-refine-q613 の S44（R・2014-10〜2023-09）。
週末の損益は月曜へ寄せ、平日だけの日次にする（run_survivors.py と同じ）。等リスク＝共通期間の日次σでそろえる。"""
import os, sys, json
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); FE = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(FE, "..", "tools"))
from fe_core import load_d1
IDX10 = ["US500", "USTECH", "US30", "GER40", "JPN225", "UK100", "FRA40", "ESP35", "AUS200", "SUI20"]
R = {}
for s in IDX10 + ["BUND", "UKGILT", "XAUUSD"]:
    d = load_d1(s); d = d[(d["time"] >= "2012-02-01") & (d["time"] < "2026-07-01")]
    R[s] = pd.Series(d["ret"].to_numpy(), index=pd.DatetimeIndex(d["time"]).tz_localize(None).normalize())
ser = {}
ser["S17b"] = pd.DataFrame(R).sort_index().mean(axis=1, skipna=True) - 0.04 / 252
t = pd.read_csv(os.path.join(FE, "s21-h1-ml-rr-weekcap-q515", "results", "trades_q534_E1.csv"))
ser["S21"] = t.groupby(pd.to_datetime(t["exit"], utc=True).dt.tz_localize(None).dt.normalize())["R"].sum()
c = pd.read_csv(os.path.join(FE, "s23-crypto-uptrend-long-q529", "results", "daily_q529.csv"), index_col=0, parse_dates=True)
ser["S23"] = c["main"]
def rd(p, col, idx="date"):
    x = pd.read_csv(os.path.join(FE, p), parse_dates=[0], index_col=0)[col]; return x
ser["S68"] = pd.concat([rd("s68-crypto-xs-momentum-q739/results/daily_q739.csv", "main_net"), rd("s68-crypto-xs-momentum-q739/results/daily_q740.csv", "main_net")])
ser["S34"] = pd.concat([rd("crypto-carry-q598/results/daily_q598.csv", "B1"), rd("crypto-carry-q598/results/daily_q599.csv", "B1")])
ser["S30"] = pd.concat([rd("jp-us-ml-xsec-q582/results/daily_jp_q582.csv", "ls"), rd("jp-ml-xsec-holdout-q583/results/daily_jp_q583.csv", "ls")])
ser["S44"] = rd("s44-fx-h1-refine-q613/results/daily_q613.csv", "S44")
for k in ser:
    v = ser[k].dropna(); v.index = pd.DatetimeIndex(v.index).tz_localize(None).normalize(); ser[k] = v.groupby(level=0).sum()
span = {k: [str(v.index.min().date()), str(v.index.max().date())] for k, v in ser.items()}
def wk(D):
    wd = D[D.index.dayofweek < 5]; we = D[D.index.dayofweek >= 5]
    we = we.groupby(lambda x: x + pd.Timedelta(days=7 - x.dayofweek)).sum()
    return wd.add(we.reindex(wd.index).fillna(0.0), fill_value=0.0)
def sh(x): x = x.dropna(); return round(float(x.mean() / x.std(ddof=1) * np.sqrt(252)), 2)
def build(names, a, b):
    idx = pd.date_range(a, b, freq="D")
    D = wk(pd.DataFrame({k: ser[k].reindex(idx).fillna(0.0) for k in names}))
    Z = D / D.std(ddof=1); return D, Z
out = {"各本の期間": span}
# A: 7 本の共通期間（S44 が 2023-09 で終わる）
names = list(ser)
a = max(ser[k].index.min() for k in names); b = min(ser[k].index.max() for k in names)
D, Z = build(names, a, b)
out["A_7本の共通期間"] = [str(a.date()), str(b.date())]
out["A_単体Sharpe"] = {k: sh(Z[k]) for k in names}
out["A_相関"] = D.corr().round(2).to_dict()
comb = {"生き残り3（S17b・S21・S23）": ["S17b", "S21", "S23"], "＋S68": ["S17b", "S21", "S23", "S68"],
        "＋S68・S34・S30": ["S17b", "S21", "S23", "S68", "S34", "S30"], "全 7 本": names,
        "S17b を除く 6 本": [n for n in names if n != "S17b"]}
out["A_合成Sharpe（等リスク）"] = {k: sh(Z[v].mean(axis=1)) for k, v in comb.items()}
# B: S44 を除く 6 本の共通期間（S68 の封印まで・〜2025-10 は S21/S23/S17b の終わり）
n6 = [n for n in names if n != "S44"]
a6 = max(ser[k].index.min() for k in n6); b6 = min(ser[k].index.max() for k in n6)
D6, Z6 = build(n6, a6, b6)
out["B_6本（S44 除く）の共通期間"] = [str(a6.date()), str(b6.date())]
out["B_単体Sharpe"] = {k: sh(Z6[k]) for k in n6}
cB = {k: [x for x in v if x != "S44"] for k, v in comb.items() if k != "全 7 本"}
out["B_合成Sharpe（等リスク）"] = {k: sh(Z6[v].mean(axis=1)) for k, v in cB.items()}
y = Z6[n6].mean(axis=1); out["B_6本合成の年ごとSharpe"] = {str(k): sh(g) for k, g in y.groupby(y.index.year)}
out["B_相関"] = D6.corr().round(2).to_dict()
os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
json.dump(out, open(os.path.join(HERE, "results", "live_all_20261117.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in out.items() if "相関" not in k}, ensure_ascii=False, indent=1))
print(pd.DataFrame(out["B_相関"]))
# 追記: S34（年 1% 前後の稼ぎを等リスクで大きく借りる形）を除いた合成と、年ごとの各本
n5 = [n for n in n6 if n != "S34"]
out["B_合成Sharpe_S34除く5本"] = sh(Z6[n5].mean(axis=1))
yy = {k: {str(yr): sh(g) for yr, g in Z6[k].groupby(Z6.index.year)} for k in n6}
out["B_各本の年ごとSharpe"] = yy
json.dump(out, open(os.path.join(HERE, "results", "live_all_20261117.json"), "w"), ensure_ascii=False, indent=1)
print("S34除く5本", out["B_合成Sharpe_S34除く5本"]); print(pd.DataFrame(yy))
