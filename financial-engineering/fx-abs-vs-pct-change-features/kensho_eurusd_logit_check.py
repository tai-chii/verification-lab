"""追い検証その2: データ修正後に事前基準を満たした EURUSD × ロジスティック回帰 × 値幅（A）を、
LightGBM と同じ 4 つの問い（偏り/タイミング・循環シフト・別データ Dukascopy・他の通貨）で確かめる。
結果を見たあとに選んだ 1 本なので探索の扱い。判定は追い検証その1と同じ規則（Q1 タイミング分>0・Q2 z≥2・
Dukascopy でも正）を全部満たしたら「本物の候補」。"""
import sys, json, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import kensho_abs_vs_pct as K, kensho_eurusd_followup as F


def walk_logit(f, kind, test_from=2008):
    X, out = K.cols(kind), []
    for yr in range(test_from, f.index.year.max() + 1):
        tr, te = f[f.index.year < yr], f[f.index.year == yr]
        if len(te):
            m = K.model("logit").fit(tr[X], tr["y"])
            out.append(pd.Series(m.predict_proba(te[X])[:, 1], index=te.index))
    return pd.concat(out)


res = {}
f = K.frame(K.load("EURUSD"))
for kind in ["A_値幅", "B_％"]:
    pos, ret = F.strat(f, walk_logit(f, kind))
    yr = ret.index.year
    bias = pd.Series(0.0, index=ret.index)
    for y in np.unique(yr):
        m = yr == y; bias[m] = pos[m].mean() * ret[m].mean()
    sr = pos * ret; timing = sr - bias
    r0 = f.loc[pos.index, "r0"]
    res[kind] = dict(年率=float(sr.mean() * 25200), 偏りの分=float(bias.mean() * 25200), タイミングの分=float(timing.mean() * 25200),
                     タイミング前後半=F.halves(timing), 循環シフトz=F.shift_z(pos, ret)[1],
                     逆張りとの一致率=float((pos == -np.sign(r0)).mean()), 買いの割合=float((pos > 0).mean()))
# 別データ
dk = pd.read_csv(F.DUKA, parse_dates=["time"]).set_index("time")[["close"]]
fdk = K.frame(dk[dk.index.dayofweek < 5])
for name, ff in [("Dukascopy", fdk), ("XM同じ窓", f[f.index.year >= 2008])]:
    for kind in ["A_値幅", "B_％"]:
        pos, ret = F.strat(ff, walk_logit(ff, kind, 2012))
        res[f"{name}/{kind}"] = dict(年率=float((pos * ret).mean() * 25200), 前後半=F.halves(pos * ret), 循環シフトz=F.shift_z(pos, ret)[1])
# 他の通貨（A）
rows = []
for s in ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", "USDJPY", "EURJPY", "GBPJPY", "AUDJPY", "NZDJPY", "CADJPY", "CHFJPY", "EURGBP"]:
    ff = K.frame(K.load(s)); pos, ret = F.strat(ff, walk_logit(ff, "A_値幅"))
    h = F.halves(pos * ret)
    rows.append(dict(通貨=s, 年率=float((pos * ret).mean() * 25200), 前半=h[0], 後半=h[1], 循環シフトz=F.shift_z(pos, ret)[1], 買いの割合=float((pos > 0).mean())))
oth = pd.DataFrame(rows).sort_values("年率", ascending=False)
res["他の通貨_A"] = oth.round(3).to_dict(orient="records")
st = dt.datetime.now().strftime("%Y%m%d_%H%M")
json.dump(res, open(K.OUT / f"追い2_logit_{st}.json", "w"), ensure_ascii=False, indent=1)
for k, v in res.items():
    if k != "他の通貨_A": print(k, {a: (np.round(b, 3) if not isinstance(b, (tuple, list)) else np.round(b, 2).tolist()) for a, b in v.items()})
print(oth.round(2).to_string()); print("stamp", st)
