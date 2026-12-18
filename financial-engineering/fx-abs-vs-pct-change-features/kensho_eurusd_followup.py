"""追い検証: EURUSD × LightGBM が前後半とも勝ったのは本物か（2026-12-18、taichi「ユーロドルを追う」）

本体（kensho_abs_vs_pct.py）では EURUSD × LightGBM が、3 通りの特徴量のすべてで前半・後半とも正だった
（％版は年率 +3.7%・二項 p=0.018・Holm p=0.22）。この追い検証は結果を見たあとに始めたので、
探索の扱い（確定には使わない）とする。問いと判定は実行前に次のとおり固定する。

■ 問いと判定（実行前に固定）
  Q1 買い寄り: 買いの割合は約 60%。戦略リターンを「年ごとの平均ポジション × その年の平均リターン」
     （偏りの分）と残り（タイミングの分）に分ける。タイミングの分が年率で正なら次へ。
  Q2 偶然の幅: ポジションの系列をリターンに対して循環シフト（20 日以上ずらす・全シフト）した分布と比べた z。
     z≥2 で「偶然では説明しにくい」。
  Q3 頑健さ:
     (a) 設定: 乱数 5 本 × 木の設定 3 通り（num_leaves 3/7/15 と木の本数 400/200/100 を組にする）＝15 本。
         前後半とも正の割合が 80% 以上で「設定に強い」。
     (b) 別データ: Dukascopy の EURUSD D1（2008〜）。学習 2008–2011、検証 2012–2026 の年ごとの
         ウォークフォワード。XM でも同じ窓で回し、両方が正なら「データに強い」。
     (c) 他の通貨: XM D1 の他の FX 15 本に同じ設定（％版）。EURUSD がその中で突出しているかを順位で見る。
  Q4 何を拾ったか: 前日の ％ の符号ごとの買いの割合、単純な規則（前日の逆張り・順張り）との向きの一致率。

  総合: Q1 のタイミング分 >0、Q2 z≥2、Q3(a)(b) をすべて満たせば「本物の候補（新しいデータで事前登録して再検証）」。
        どれかが欠ければ「偶然か偏りで説明がつく」。
"""
import sys, json, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import kensho_abs_vs_pct as K

OUT = K.OUT
XM = K.DATA
DUKA = Path("/Users/goyataichi/ワークスペース/検証/verification-lab/financial-engineering/oshime-d1-yahoo-close-recheck/work_duka/data_EURUSD_D1_dukascopy.csv")
PARAMS = [dict(num_leaves=3, n_estimators=400), dict(num_leaves=7, n_estimators=200), dict(num_leaves=15, n_estimators=100)]


def lgbm(seed=0, num_leaves=7, n_estimators=200):
    import lightgbm as lgb
    return lgb.LGBMClassifier(n_estimators=n_estimators, learning_rate=0.03, num_leaves=num_leaves, min_child_samples=50,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=seed, verbose=-1)


def walk(f, kind="B_％", test_from=2008, **mk):
    X, out = K.cols(kind), []
    for yr in range(test_from, f.index.year.max() + 1):
        tr, te = f[f.index.year < yr], f[f.index.year == yr]
        if len(te):
            m = lgbm(**mk).fit(tr[X], tr["y"])
            out.append(pd.Series(m.predict_proba(te[X])[:, 1], index=te.index))
    return pd.concat(out)


def strat(f, p):
    t = f.loc[p.index]
    pos = pd.Series(np.where(p > 0.5, 1.0, -1.0), index=t.index)
    return pos, t["ret_next"]


def halves(x, split=2017):
    y = x.index.year
    return float(x[y < split].mean() * 252 * 100), float(x[y >= split].mean() * 252 * 100)


def shift_z(pos, ret, min_shift=20):
    real = float((pos * ret).mean())
    p, r = pos.values, ret.values
    null = np.array([np.mean(np.roll(p, s) * r) for s in range(min_shift, len(p) - min_shift)])
    return real, float((real - null.mean()) / null.std()), float((null >= real).mean())


def load_xm(sym):
    return K.frame(K.load.__wrapped__(sym) if hasattr(K.load, "__wrapped__") else K.load(sym))


def main():
    res = {}
    f = K.frame(K.load("EURUSD"))
    p = walk(f, seed=0)
    pos, ret = strat(f, p)
    sr = pos * ret
    # Q1 偏りとタイミング
    yr = ret.index.year
    bias = pd.Series(0.0, index=ret.index)
    for y in np.unique(yr):
        m = yr == y
        bias[m] = pos[m].mean() * ret[m].mean()
    timing = sr - bias
    res["Q1"] = dict(戦略年率=float(sr.mean() * 252 * 100), 偏りの分年率=float(bias.mean() * 252 * 100),
                     タイミングの分年率=float(timing.mean() * 252 * 100), タイミング前後半=halves(timing),
                     ずっと買い年率=float(ret.mean() * 252 * 100), ずっと買い前後半=halves(ret),
                     年ごとの買いの割合={int(y): round(float((pos[yr == y] > 0).mean()), 3) for y in np.unique(yr)})
    # Q2 循環シフト
    real, z, pval = shift_z(pos, ret)
    res["Q2"] = dict(日次平均bp=real * 1e4, z=z, 片側p=pval)
    # Q3a 設定
    rows = []
    for seed in range(5):
        for pr in PARAMS:
            pp = walk(f, seed=seed, **pr)
            po, re = strat(f, pp)
            h = halves(po * re)
            rows.append(dict(seed=seed, **pr, 年率=float((po * re).mean() * 252 * 100), 前半=h[0], 後半=h[1]))
            print("Q3a", rows[-1], flush=True)
    q3a = pd.DataFrame(rows)
    res["Q3a"] = dict(前後半とも正の割合=float(((q3a.前半 > 0) & (q3a.後半 > 0)).mean()),
                      年率の中央値=float(q3a.年率.median()), 年率の最小=float(q3a.年率.min()), 年率の最大=float(q3a.年率.max()))
    # Q3b 別データ（Dukascopy）。XM も同じ窓で
    dk = pd.read_csv(DUKA, parse_dates=["time"]).set_index("time")[["close"]]
    dk = dk[dk.index.dayofweek < 5]
    fdk = K.frame(dk)
    q3b = {}
    for name, ff in [("Dukascopy", fdk), ("XM", f[f.index.year >= 2008])]:
        pp = walk(ff, test_from=2012)
        po, re = strat(ff, pp)
        s = po * re
        q3b[name] = dict(年率=float(s.mean() * 252 * 100), 前後半=halves(s), 循環シフトz=shift_z(po, re)[1], 本数=len(s))
        print("Q3b", name, q3b[name], flush=True)
    res["Q3b"] = q3b
    # Q3c 他の通貨
    fx = [s for s in ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", "USDJPY", "EURJPY", "GBPJPY",
                      "AUDJPY", "NZDJPY", "CADJPY", "CHFJPY", "EURGBP"]]
    rows = []
    for s in fx:
        ff = K.frame(K.load(s))
        pp = walk(ff)
        po, re = strat(ff, pp)
        h = halves(po * re)
        rows.append(dict(通貨=s, 年率=float((po * re).mean() * 252 * 100), 前半=h[0], 後半=h[1],
                         循環シフトz=shift_z(po, re)[1], ずっと買い年率=float(re.mean() * 252 * 100), 買いの割合=float((po > 0).mean())))
        print("Q3c", rows[-1], flush=True)
    q3c = pd.DataFrame(rows).sort_values("年率", ascending=False)
    res["Q3c"] = q3c.round(3).to_dict(orient="records")
    # Q4 何を拾ったか
    r0 = f.loc[pos.index, "r0"]
    res["Q4"] = dict(前日上げの翌日の買い割合=float((pos[r0 > 0] > 0).mean()), 前日下げの翌日の買い割合=float((pos[r0 < 0] > 0).mean()),
                     逆張りとの一致率=float((pos == -np.sign(r0)).mean()),
                     逆張り規則の年率=float((-np.sign(r0) * ret).mean() * 252 * 100),
                     順張り規則の年率=float((np.sign(r0) * ret).mean() * 252 * 100))
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    q3a.to_csv(OUT / f"追い_設定_{stamp}.csv", index=False)
    q3c.to_csv(OUT / f"追い_他通貨_{stamp}.csv", index=False)
    pd.DataFrame({"戦略": sr, "偏りの分": bias, "タイミングの分": timing, "ずっと買い": ret}).to_parquet(OUT / f"追い_分解_{stamp}.parquet")
    json.dump(res, open(OUT / f"追い_result_{stamp}.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "Q3c"}, ensure_ascii=False, indent=1))
    print(q3c.round(2).to_string()); print("stamp", stamp)


if __name__ == "__main__":
    main()
