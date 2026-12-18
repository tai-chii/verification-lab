# -*- coding: utf-8 -*-
"""Q602 S35: FX 10 本・H4・ML が「入るか・方向・RR」を選ぶ。XM の実スプレッド・実スワップで学習し評価する。事前登録: 事前登録_q602.md（変更禁止）。
実行（Mac）: 作業層/大容量/venv_forward/bin/python kensho_s35_fx_h4_q602.py"""
import datetime, json, os, sys, time
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); FE = "/Users/goyataichi/ワークスペース/検証/verification-lab/financial-engineering"; WS = "/Users/goyataichi/ワークスペース"
S21 = os.path.join(FE, "s21-h1-ml-rr-weekcap-q515"); sys.path[:0] = [S21, os.path.join(FE, "s21-real-swap-q592"), os.path.join(FE, "..", "tools")]
import kensho_s21_h1_ml_rr_q515 as K
import kensho_s21_walkforward_q518 as W
import kensho_s21d_relthr_wf_q519 as Q
import kensho_s21_real_swap_q592 as C
from fe_core.data import SEAL_END
from fe_core.metrics import nw_t
from composite_gate import gate

H1 = os.path.join(WS, "作業層", "大容量", "market_data", "H1")
SYMS = K.SYMS[:10]; K.SYMS = SYMS; K.CLASS = {s: 0 for s in SYMS}; K.HOLD_RATE = {0: 0.0}   # 保有コストは下の実スワップで引く
K.LGB_PARAMS = {**K.LGB_PARAMS, "n_jobs": 4}
CUT = pd.Timedelta(hours=2); SPLIT = pd.Timestamp("2020-01-01", tz="UTC"); WED = 2


def _nycut(t, freq):   # 確かめ（2026-12-18）: 区切りを NY の壁時計 17:00 起点に（夏冬とも）
    import numpy as _np
    loc = t.dt.tz_convert("America/New_York").dt.tz_localize(None)
    g = (loc + pd.Timedelta(hours=7)).dt.floor(freq) - pd.Timedelta(hours=7)
    return g.dt.tz_localize("America/New_York", ambiguous=_np.ones(len(g), bool), nonexistent="shift_forward").dt.tz_convert("UTC")


def to_h4(d):
    g = _nycut(d["time"], "4h")
    a = {"time": ("time", "first"), "open": ("open", "first"), "high": ("high", "max"), "low": ("low", "min"), "close": ("close", "last"), "volume": ("volume", "sum"), "n": ("time", "size")}
    for c, f in (("open", "first"), ("high", "max"), ("low", "min"), ("close", "last")): a[f"ask_{c}"] = (f"ask_{c}", f)
    h = d.assign(g=g).groupby("g").agg(**a).reset_index()
    h["time"] = h["g"]; return h.drop(columns=["g"])


def night_weight(days):
    """サーバー日 days[i] から i+1 への晩の倍率。土日は 0、水曜は 3。"""
    w = pd.DatetimeIndex(days).weekday.to_numpy(); return np.where(w >= 5, 0.0, np.where(w == WED, 3.0, 1.0))


def swap_R(d, s, X, D, T, P_by_a):
    """各行動のスワップ（R）。実スワップは受け取りが正。"""
    n = len(d); t = pd.DatetimeIndex(d["time"]); sd = t.tz_convert("Europe/Athens").normalize().tz_localize(None)
    d0 = sd.min(); axis = pd.date_range(d0, sd.max()); cum = np.r_[0.0, np.cumsum(night_weight(axis))]
    si = (sd - d0).days.to_numpy(); ud = t.tz_localize(None).to_numpy("datetime64[D]").astype(np.int64); S = np.full(X.shape, np.nan)
    for a, (dr, _) in enumerate(K.ACTIONS):
        ok = np.where(X[:, a] >= 0)[0]; e = ok + 1; ng = cum[si[X[ok, a]]] - cum[si[e]]
        S[ok, a] = C.annual(s, np.full(len(ok), dr), ud[e], T) / 365 * ng * P_by_a[a][e] / D[ok]
    return S


def build(T):
    out = {}
    for s in SYMS:
        t0 = time.time(); d = K.load(H1, s); d = d[d["time"] < pd.Timestamp(SEAL_END, tz="UTC")].reset_index(drop=True)  # 封印済み: SEAL_END で切る
        h = to_h4(d); h = h[h["high"] != h["low"]].reset_index(drop=True); spr0 = (h["ask_close"] - h["close"]).clip(lower=0)
        spr = np.maximum(spr0, C.XMREL[s] * h["close"]).shift(1).bfill()
        for c in ("open", "high", "low", "close"): h[f"ask_{c}"] = h[c] + spr
        h["spr"] = spr; R, X, D = K.labels(h, s); F = K.features(h, D, s).drop(columns=["vol_ratio"])
        P = [h["ask_open"].to_numpy(float) if dr == 1 else h["open"].to_numpy(float) for dr, _ in K.ACTIONS]
        S = swap_R(h, s, X, D, T, P); G = R.copy(); Rn = R + S
        gap = np.r_[(h["time"].to_numpy()[1:] - h["time"].to_numpy()[:-1]) / np.timedelta64(1, "h"), 0.0] > 8   # 次の足が週明け＝再開の 1 本目に入らない
        Rn[gap, :] = np.nan
        c_spr = (spr.to_numpy() / D)
        out[s] = dict(time=h["time"].reset_index(drop=True), R=Rn, X=X, F=F, S=S, gross=G, cR=c_spr, D=D, spr=spr.to_numpy(), n=len(h))
        print(f"  {s}: H4 {len(h)} 本・spr/D 中央 {np.nanmedian(c_spr):.3f}・{time.time()-t0:.0f}s", flush=True)
    return out


def ev(r, days, idx):
    g = r.groupby(days).sum().reindex(idx, fill_value=0.0); p, n = r[r > 0].sum(), -r[r < 0].sum()
    return dict(n=int(len(r)), mean_R=float(r.mean()), total_R=float(r.sum()), win=float((r > 0).mean()), pf=float(p / n), t_nw=float(nw_t(g.to_numpy())), maxdd_R=float((g.cumsum() - g.cumsum().cummax()).min()), sharpe=float(g.mean() / g.std(ddof=1) * np.sqrt(252)))


def main():
    T = C.rate_table(); print("ラベル・特徴量", flush=True); data = build(T); ts = []
    for Y in W.YEARS:
        t0 = time.time(); s0, s1 = W.TS(Y), W.TS(Y + 1); models, ntr = Q.train_window(data, s0, None, step=1)
        tr = Q.rel_policy_trades(data, models, s0, s1).assign(fold=Y); ts.append(tr)
        print(f"{Y}: 学習 {ntr} 行・{len(tr)} 件・平均 {tr['R'].mean():+.4f}R・{time.time()-t0:.0f}s", flush=True)
    t = pd.concat(ts, ignore_index=True)
    for k in ("sw", "gross", "cost", "hh"): t[k] = 0.0
    for s, g in t.groupby("sym"):
        o = data[s]; i = g["i"].to_numpy(); a = g["a"].to_numpy(); x = o["X"][i, a]
        t.loc[g.index, "sw"] = o["S"][i, a]; t.loc[g.index, "gross"] = o["gross"][i, a]; t.loc[g.index, "cost"] = o["cR"][i + 1]
        tn = o["time"].dt.tz_convert(None).to_numpy(); t.loc[g.index, "hh"] = (tn[x] - tn[i + 1]) / np.timedelta64(1, "h")
    t["dr"] = t["a"].map(lambda a: K.ACTIONS[a][0]); et = pd.to_datetime(t["entry"], utc=True); ex = pd.to_datetime(t["exit"], utc=True); dow = ex.dt.dayofweek
    t["xd"] = (ex + pd.to_timedelta(np.where(dow >= 5, 7 - dow, 0), unit="D")).dt.tz_localize(None).dt.normalize()
    idx = pd.bdate_range(W.TS(W.YEARS[0]).tz_localize(None), t["xd"].max()); t.to_csv(os.path.join(HERE, "results", "trades_q602.csv"), index=False)
    al = ev(t["R"], t["xd"], idx); a_, b_ = t[et < SPLIT], t[et >= SPLIT]; z, nm, ns = K.null_z(data, t, B=200)
    res = dict(qid="Q602", strategy="S35", 全体=al, 前半_mean_R=float(a_["R"].mean()), 後半_mean_R=float(b_["R"].mean()), 帰無=dict(z=z, mean=nm, sd=ns),
               コスト前_mean_R=float((t["R"] + t["cost"] - t["sw"]).mean()), 値動き_R=float(t["gross"].mean()), スプレッド_R=float(t["cost"].mean()), スワップ_R=float(t["sw"].mean()), 平均保有時間=float(t["hh"].mean()),
               スプレッド2倍_mean_R=float((t["R"] - t["cost"]).mean()), スプレッド2倍_PF=float((lambda r: r[r > 0].sum() / -r[r < 0].sum())(t["R"] - t["cost"])), 月間件数=float(len(t) / (len(idx) / 21)),
               銘柄={k: dict(n=int(len(g)), R=float(g["R"].mean()), sw=float(g["sw"].mean())) for k, g in t.groupby("sym")}, 方向={("買" if k > 0 else "売"): dict(n=int(len(g)), R=float(g["R"].mean())) for k, g in t.groupby("dr")},
               年={int(k): dict(n=int(len(g)), R=float(g["R"].mean())) for k, g in t.groupby("fold")})
    dl = t.groupby("xd")["R"].sum().reindex(idx, fill_value=0.0); dl.rename("S35").to_csv(os.path.join(HERE, "results", "daily_q602.csv")); cg = gate(dl, "S35"); res["composite"] = cg
    cor_ok = all(v <= 0.15 for v in cg["相関"].values()); cs = cg["合成Sharpe"]; c_ok = cor_ok and cg["単体Sharpe"]["全"] >= 0.5 and cs["全"][1] >= cs["全"][0] and cs["後"][1] >= cs["後"][0]
    ck = dict(PF=al["pf"] >= 1.05, t=al["t_nw"] >= 1.5, 前後半=res["前半_mean_R"] > 0 and res["後半_mean_R"] > 0, 帰無=z >= 1.5, composite=bool(c_ok))
    res["関門"] = ck; res["判定"] = "フォワード候補" if all(ck.values()) else "棄却"; res["generated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    json.dump(res, open(os.path.join(HERE, "results", "result_q602.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=float)); print("done", flush=True)


if __name__ == "__main__":
    main()
