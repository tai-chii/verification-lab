"""Numerai v6.0 で、11-05 まで出していた作り方の 4 枠を作り直す（2026-12-04・凍結を解いた日）。

なぜ: Numerai が v5.3 の live を配らなくなり（2026-12-04 の試し実行で
"/mount/data/20261202/v5.3/live.parquet does not exist"）、v5.3 で作った .pkl は動かない。
v6.0 は特徴量（small 101・medium 351）も目的変数も入れ替わったので、前のモデルは移せない。
前と同じ「作り方」をそのまま v6.0 に当てる。どれを出すかを点で選ぶ実験ではない（4 枠とも作り方で決まっている）。

  taichi      = 公式の例と同じ LightGBM（n_estimators=2000, lr=0.01, max_depth=5, num_leaves=31, colsample=0.1）・small・target・4 エラに 1 つ
  taichi_fn   = taichi の予測を small 特徴量＋定数で 50% 中和（05 の B と同じ計算）
  taichi_md   = 同じ LightGBM・medium
  taichi_mdfn = taichi_md の予測を small 特徴量で 50% 中和（10 の K と同じ計算）
  taichi_te   = 目的変数 xerxes_60 が v6.0 に無いので作らない

検証期間（validation の target のあるエラ）の点は記録だけ（判定に使わない）。
v6.0 はエラの列が date（銘柄名 numerai_ticker も見える）。date をエラとして扱う。
エラごとの numerai_corr（numerai_tools）の平均・std・平均/std。

使い方（Python 3.12 で。Numerai の実行環境 numerai_predict_py_3_12 と版を合わせるため）:
  uv run --python 3.12 --with numerapi,lightgbm,pandas,pyarrow,cloudpickle,numerai-tools,scipy python 12_v6_rebuild.py
データ: 作業層/大容量/numerai_v6/（features.json・train.parquet・validation.parquet）
出力: models/v6_*.txt（LightGBM）・uploads/v6_<枠>_predict.pkl・results/v6_rebuild.csv
"""
import json, os, platform, sys, time
import numpy as np, pandas as pd, lightgbm as lgb, cloudpickle

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.expanduser("~/ワークスペース/作業層/大容量/numerai_v6")
meta = json.load(open(os.path.join(DATA, "features.json")))
TEXT = {"feature_country"}  # v6.0 の文字の特徴量（国）。前の作り方は数値の特徴量だけなので外す（small 101→100・medium 351→350）
SMALL, MEDIUM = [[f for f in meta["feature_sets"][k] if f not in TEXT] for k in ("small", "medium")]
ALL = list(dict.fromkeys(MEDIUM + SMALL))
PARAMS = dict(n_estimators=2000, learning_rate=0.01, max_depth=5, num_leaves=2 ** 5 - 1, colsample_bytree=0.1, verbose=-1)
os.makedirs(os.path.join(HERE, "models"), exist_ok=True); os.makedirs(os.path.join(HERE, "uploads"), exist_ok=True)
os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:6.0f}s]", *a, flush=True)

tr = pd.read_parquet(os.path.join(DATA, "train.parquet"), columns=["date", "target"] + ALL).rename(columns={"date": "era"})  # v6.0 はエラの列が date
eras = tr.era.unique(); tr = tr[tr.era.isin(eras[::4]) & tr.target.notna()]
log(f"train: {len(eras)} エラ → 4 に 1 つで {tr.era.nunique()} エラ・{len(tr):,} 行")

boosters = {}
for name, feats in (("small", SMALL), ("medium", MEDIUM)):
    m = lgb.LGBMRegressor(**PARAMS).fit(tr[feats], tr["target"])
    path = os.path.join(HERE, "models", f"v6_{name}.txt"); m.booster_.save_model(path)
    boosters[name] = lgb.Booster(model_file=path)
    log(f"学習済み: {name}（{len(feats)} 本）→ {path}")
del tr


def make_predict(booster, feats, neut_feats, proportion):
    def predict(live_features: pd.DataFrame, live_benchmark_models: pd.DataFrame = None) -> pd.DataFrame:
        import numpy as np, pandas as pd
        p = pd.Series(booster.predict(live_features[feats].values), index=live_features.index)
        if proportion > 0:  # numerai_tools.scoring.neutralize と同じ: 順位を特徴量＋定数で回帰し、proportion 分を引く
            v = p.rank(pct=True).values
            F = np.hstack([live_features[neut_feats].values.astype(float), np.ones((len(live_features), 1))])
            v = v - proportion * F @ np.linalg.lstsq(F, v, rcond=1e-6)[0]
            p = pd.Series(v, index=live_features.index)
        return p.rank(pct=True).to_frame("prediction")
    return predict


SLOTS = {
    "taichi": make_predict(boosters["small"], SMALL, None, 0.0),
    "taichi_fn": make_predict(boosters["small"], SMALL, SMALL, 0.5),
    "taichi_md": make_predict(boosters["medium"], MEDIUM, None, 0.0),
    "taichi_mdfn": make_predict(boosters["medium"], MEDIUM, SMALL, 0.5),
}

# 検証期間の点（記録だけ）。エラごとに予測関数をそのまま通す＝live と同じ 1 エラずつの中和
from numerai_tools.scoring import numerai_corr
va = pd.read_parquet(os.path.join(DATA, "validation.parquet"), columns=["date", "data_type", "target"] + ALL).rename(columns={"date": "era"})
va = va[(va.data_type == "validation") & va.target.notna()]
log(f"validation: {va.era.nunique()} エラ・{len(va):,} 行")
rows = []
for slot, fn in SLOTS.items():
    sc = []
    for era, g in va.groupby("era", sort=True):
        pr = fn(g[ALL], None)
        sc.append(numerai_corr(pr, g["target"]).iloc[0])
    sc = np.array(sc)
    rows.append(dict(slot=slot, eras=len(sc), corr_mean=sc.mean(), corr_std=sc.std(ddof=1),
                     sharpe=sc.mean() / sc.std(ddof=1), pos_share=(sc > 0).mean()))
    log(f"{slot}: CORR {sc.mean():.4f}（std {sc.std(ddof=1):.4f}・平均/std {rows[-1]['sharpe']:.2f}・正のエラ {rows[-1]['pos_share']:.0%}）")
pd.DataFrame(rows).assign(data="v6.0", python=platform.python_version(), made=time.strftime("%Y-%m-%d %H:%M")).to_csv(
    os.path.join(HERE, "results", "v6_rebuild.csv"), index=False)

# 提出用の .pkl。読み戻して 1 エラで形を確かめる
one = va[va.era == va.era.iloc[0]]
for slot, fn in SLOTS.items():
    out = os.path.join(HERE, "uploads", f"v6_{slot}_predict.pkl")
    with open(out, "wb") as f:
        cloudpickle.dump(fn, f)
    r = cloudpickle.load(open(out, "rb"))(one[meta["feature_sets"]["all"]] if set(meta["feature_sets"]["all"]) <= set(one.columns) else one[ALL], None)
    assert list(r.columns) == ["prediction"] and len(r) == len(one) and r.prediction.between(0, 1).all()
    log(f"作成: {out}（{os.path.getsize(out)/1e6:.1f}MB）")
log(f"終わり / Python {platform.python_version()}（アップロードは numerai_predict_py_3_12 を選ぶ）")
