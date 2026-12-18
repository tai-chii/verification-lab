"""前日比を「値幅（円・ドル）」で学習するか「％」で学習するか（USDJPY・EURUSD 日足）

taichi の依頼（2026-12-18）: 終値と前日終値の差を、値幅で学習したモデル・％で学習したモデル・
両方を学習したモデルで検証する。きっかけは「前日終値比でロウソク足を描くと数学的に綺麗」という話。

■ 仮説（実行前に固定）
  H1: 値幅は価格の水準に比例して大きさが変わる（USDJPY 76→160 円）ので、学習期間と検証期間で
      尺度がずれる。％の特徴量の方が成績が良いか、少なくとも悪くない。
  H2: 両方を入れると、値幅÷％＝価格の水準を木のモデルが復元できてしまう。水準は定常でないので
      過学習しやすく、％だけより悪くなる。
  H0（帰無）: どの特徴量でも翌日の向きは当たらない（正解率 50% 前後・戦略リターン 0）。

■ 定義
  データ: XM MT5 の D1（作業層/大容量/market_data_xm/mt5_data/XMTrading-MT5 3/D1）2000-01〜2026-10。
  d_t = C_t − C_{t−1}（値幅。USDJPY は円、EURUSD はドル）、r_t = C_t / C_{t−1} − 1（％）。
  特徴量: 直近 10 本のラグ。A=値幅 d_{t..t−9}、B=％ r_{t..t−9}、C=A と B の両方（20 個）。
  目的変数: 翌日の向き y = 1[C_{t+1} > C_t]。
  モデル: (1) ロジスティック回帰（学習期間で標準化）、(2) LightGBM（浅い木・固定の設定）。
  検証: 拡張ウィンドウのウォークフォワード。2008〜2026 の各年を、その前年までの全データで学習して予測。
  戦略: p>0.5 なら買い、そうでなければ売り。日次リターン = 向き × r_{t+1}。
        コスト後は向きが変わるたびに 1 pip（USDJPY 0.01 円、EURUSD 0.0001 ドル）を引く（記述のみ）。

■ 判定（事前固定）
  「当たる」: 正解率が 50% を超え、二項検定 p<0.05、かつ前半（2008–2016）と後半（2017–2026）の
             両方で戦略リターンが正。満たさなければ「当たらない」。
  「A と B の差」: 日ごとの戦略リターンの差の対応のある t 検定（年ブロックのブートストラップでも確認）。
             |t|≥2 かつ前後半で符号が同じなら差あり。それ以外は差なし。
  比べる組は 2 通貨 × 2 モデル × 3 特徴量 = 12 本。多重比較は Holm で補正した p も出す。
"""
import json, sys, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
import lightgbm as lgb

DATA = Path("/Users/goyataichi/ワークスペース/作業層/大容量/market_data_xm/mt5_data/XMTrading-MT5 3/D1")
OUT = Path(__file__).parent / "results"
LAGS, TEST_FROM, SPLIT = 10, 2008, 2017
PIP = {"USDJPY": 0.01, "EURUSD": 0.0001}
FEATS = {"A_値幅": "d", "B_％": "r", "C_両方": "dr"}


def load(sym):
    d = pd.read_parquet(DATA / f"{sym}.parquet")
    # XM の D1 は 21:00 UTC（夏時間）/ 22:00 UTC（冬時間）に始まり 24 時間後に終わる。終わる日を日付にする。
    # 2026-12-18 の初回は +2h で正規化しており、夏の足が 1 日早い日付になって夏の月曜の足が落ちていた（修正済み）
    d["date"] = (d["time"] + pd.Timedelta(hours=4)).dt.tz_localize(None).dt.normalize()
    d = d[d["date"].dt.dayofweek < 5].drop_duplicates("date", keep="last").set_index("date").sort_index()
    return d[["close"]]


def frame(px):
    f = pd.DataFrame(index=px.index)
    c = px["close"]
    d, r = c.diff(), c.pct_change()
    for k in range(LAGS):
        f[f"d{k}"] = d.shift(k)
        f[f"r{k}"] = r.shift(k)
    f["close"] = c
    f["ret_next"] = r.shift(-1)
    f["y"] = (c.shift(-1) > c).astype(int)
    f.loc[f["ret_next"].isna(), "y"] = np.nan
    return f.dropna()


def cols(kind):
    return [f"{p}{k}" for p in FEATS[kind] for k in range(LAGS)]


def model(name):
    if name == "logit":
        return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000))
    return lgb.LGBMClassifier(n_estimators=200, learning_rate=0.03, num_leaves=7, min_child_samples=50,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=0, verbose=-1)


def walk(f, kind, mname):
    X, preds = cols(kind), []
    for yr in range(TEST_FROM, f.index.year.max() + 1):
        tr, te = f[f.index.year < yr], f[f.index.year == yr]
        if len(te) == 0:
            continue
        m = model(mname).fit(tr[X], tr["y"])
        preds.append(pd.Series(m.predict_proba(te[X])[:, 1], index=te.index))
    return pd.concat(preds)


def summarize(f, p, pip):
    t = f.loc[p.index]
    pos = np.where(p > 0.5, 1.0, -1.0)
    ret = pos * t["ret_next"].values
    flips = np.abs(np.diff(np.r_[0, pos])) / 2
    ret_cost = ret - flips * pip / t["close"].values
    hit = (pos > 0) == (t["y"].values == 1)
    n, k = len(hit), int(hit.sum())
    yrs = t.index.year
    half = {h: ret[(yrs < SPLIT) if h == "前半" else (yrs >= SPLIT)] for h in ["前半", "後半"]}
    ann = lambda x: float(np.mean(x) * 252 * 100)
    shp = lambda x: float(np.mean(x) / np.std(x) * np.sqrt(252))
    return dict(n=n, 正解率=k / n, 二項p=float(stats.binomtest(k, n, 0.5, alternative="greater").pvalue),
                年率リターン_pct=ann(ret), シャープ=shp(ret), コスト後年率_pct=ann(ret_cost),
                前半年率_pct=ann(half["前半"]), 後半年率_pct=ann(half["後半"]),
                買いの割合=float((pos > 0).mean())), pd.Series(ret, index=t.index)


def block_boot_t(diff, B=2000, seed=0):
    rng = np.random.default_rng(seed)
    groups = [g.values for _, g in diff.groupby(diff.index.year)]
    means = [np.mean(np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])) for _ in range(B)]
    return float(np.mean(diff) / np.std(means))


def holm(ps):
    order = np.argsort(ps); m = len(ps); adj = np.empty(m); run = 0
    for i, j in enumerate(order):
        run = max(run, (m - i) * ps[j]); adj[j] = min(1, run)
    return adj


def main():
    OUT.mkdir(exist_ok=True)
    res, rets, rows = {}, {}, []
    for sym in ["USDJPY", "EURUSD"]:
        f = frame(load(sym))
        res[sym] = {"期間": [str(f.index[0].date()), str(f.index[-1].date())], "本数": len(f),
                    "価格の範囲": [float(f["close"].min()), float(f["close"].max())]}
        for mname in ["logit", "lgbm"]:
            for kind in FEATS:
                p = walk(f, kind, mname)
                s, r = summarize(f, p, PIP[sym])
                rets[(sym, mname, kind)] = r
                res[sym][f"{mname}/{kind}"] = s
                rows.append(dict(通貨=sym, モデル=mname, 特徴量=kind, **s))
                print(sym, mname, kind, {k: round(v, 4) if isinstance(v, float) else v for k, v in s.items()}, flush=True)
    tab = pd.DataFrame(rows)
    tab["Holm_p"] = holm(tab["二項p"].values)
    # A・C を B と比べる（日ごとの戦略リターンの差）
    comp = []
    for sym in ["USDJPY", "EURUSD"]:
        for mname in ["logit", "lgbm"]:
            b = rets[(sym, mname, "B_％")]
            for kind in ["A_値幅", "C_両方"]:
                dif = (rets[(sym, mname, kind)] - b) * 1e4
                yrs = dif.index.year
                comp.append(dict(通貨=sym, モデル=mname, 比較=f"{kind} − B_％", 差_bp毎日=float(dif.mean()),
                                 t=float(stats.ttest_1samp(dif, 0).statistic), 年ブロックboot_t=block_boot_t(dif),
                                 前半差=float(dif[yrs < SPLIT].mean()), 後半差=float(dif[yrs >= SPLIT].mean()),
                                 向きの一致率=float((np.sign(rets[(sym, mname, kind)]) == np.sign(b)).mean())))
    comp = pd.DataFrame(comp)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    tab.to_csv(OUT / f"成績_{stamp}.csv", index=False)
    comp.to_csv(OUT / f"比較_{stamp}.csv", index=False)
    pd.DataFrame({f"{a}/{b}/{c}": v for (a, b, c), v in rets.items()}).to_parquet(OUT / f"日次リターン_{stamp}.parquet")
    json.dump(res, open(OUT / f"result_{stamp}.json", "w"), ensure_ascii=False, indent=1)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    print(tab.round(4).to_string()); print(comp.round(3).to_string()); print("stamp", stamp)


if __name__ == "__main__":
    main()
