# -*- coding: utf-8 -*-
"""composite の関門の比べる相手を、記録中の全部に広げるための系列（2026-11-17 taichi「B」＝判断待ち 45）。
run_survivors.py の 3 本（S17b・S21・S23・2017-08〜2025-10）に足す 3 本:
- S68: s68-crypto-xs-momentum-q739 の daily_q739.csv（開発）＋ daily_q740.csv（封印・TradFi の除外を直した版）の main_net
- S30: jp-us-ml-xsec-q582 の daily_jp_q582.csv（開発）＋ jp-ml-xsec-holdout-q583 の daily_jp_q583.csv（封印）の ls
- S34: crypto-carry-q598 の daily_q598.csv の B1（開発）＋ daily_q599.csv の B1（封印）
S44・S53 は S21 の FX と同じ源なので S21 で代表させる（足さない）。
作り方は run_survivors.py と同じ: 週末の損益を月曜へ寄せた平日の日次、各本を自分の期間の日次σで割る（等リスク）。
期間は本ごとに違うので、外側は NaN のまま（composite_gate.py が重なる日だけで相関を測る）。"""
import os
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); FE = os.path.join(HERE, "..")
def rd(p, col):
    x = pd.read_csv(os.path.join(FE, p), parse_dates=[0], index_col=0)[col].dropna()
    x.index = pd.DatetimeIndex(x.index).tz_localize(None).normalize(); return x.groupby(level=0).sum()
ser = {"S68 暗号の横断モメンタム": pd.concat([rd("s68-crypto-xs-momentum-q739/results/daily_q739.csv", "main_net"), rd("s68-crypto-xs-momentum-q739/results/daily_q740.csv", "main_net")]),
       "S30 日本株の横断 ML": pd.concat([rd("jp-us-ml-xsec-q582/results/daily_jp_q582.csv", "ls"), rd("jp-ml-xsec-holdout-q583/results/daily_jp_q583.csv", "ls")]),
       "S34 暗号の四半期ベーシス": pd.concat([rd("crypto-carry-q598/results/daily_q598.csv", "B1"), rd("crypto-carry-q598/results/daily_q599.csv", "B1")])}
out = {}
for k, v in ser.items():
    v = v.groupby(level=0).sum(); idx = pd.date_range(v.index.min(), v.index.max(), freq="D"); v = v.reindex(idx).fillna(0.0)
    wd = v[v.index.dayofweek < 5]; we = v[v.index.dayofweek >= 5]
    we = we.groupby(lambda x: x + pd.Timedelta(days=7 - x.dayofweek)).sum()
    v = wd.add(we.reindex(wd.index).fillna(0.0), fill_value=0.0)
    out[k] = v / v.std(ddof=1)
E = pd.DataFrame(out).sort_index()
E.to_csv(os.path.join(HERE, "results", "survivors_daily_eqrisk_ext.csv"))
print({k: [str(v.dropna().index.min().date()), str(v.dropna().index.max().date())] for k, v in E.items()})
