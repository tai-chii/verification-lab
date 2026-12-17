# -*- coding: utf-8 -*-
"""記録中の bot どうしの「エッジの離れ具合」を、いくつかの角度でまとめて測る（記述・関門に使わない・2026-12-17）。

既にあるもの（重ねない）: 日次相関と等リスク合成の Sharpe は run_survivors.py・run_live_all_20261117.py、
候補 1 本を足す関門は tools/composite_gate.py。ここで足すのは、組ごとの
  1. 日次・週次・月次の相関（日次には 95% の幅）と「両方が動いた日だけ」の相関
  2. 悪い日の重なり（A の下位 10% の日に B も下位 10% に入った割合。無関係なら 10%）と、その日の B の平均
  3. 相関の時期による変化（1 年＝252 日の窓をずらした相関の最小・最大）
  4. 2 本を等リスクで合わせた Sharpe と、良いほうの単体との差
を、(A) 検証期間をつないだ長い系列 と (B) トレード/forward のデモ記録（短い・参考）の 2 つで出す。

系列: (A) results/survivors_daily_eqrisk.csv（S17b・S21・S23）・survivors_daily_eqrisk_ext.csv（S68・S30・S34）・
      s44-fx-h1-refine-q613/results/daily_q613.csv（S44）。どれも週末の損益を月曜へ寄せた平日の日次。
      (B) 検証/トレード/forward/<S>/記録/ を読むだけ（書かない）。取引ごとの記録（S21・S44・S53）は決済日で合計し、
      記録の期間内で取引の無い日は 0。
実行: python3 離れ具合.py（Mac・数秒・pandas/numpy のみ）→ results/離れ具合.json・離れ具合.md
"""
import datetime, json, os, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)); FE = os.path.join(HERE, ".."); RES = os.path.join(HERE, "results")
FWD = os.path.normpath(os.path.join(HERE, "..", "..", "..", "トレード", "forward"))
WIN = 252          # 相関をずらして測る窓（約 1 年）
TAIL = 0.10        # 悪い日 = 下位 10%
MIN_OV = 250       # (A) で組を測る最低の重なり日数
MIN_OV_FWD = 15    # (B) で組を測る最低の重なり日数


def to_weekday(s: pd.Series) -> pd.Series:
    """週末の損益を次の月曜へ寄せ、平日だけの日次にする（run_live_all_20261117.py の wk と同じ考え）。"""
    s = s.copy(); s.index = pd.DatetimeIndex(s.index).tz_localize(None).normalize(); s = s.groupby(level=0).sum(min_count=1)
    we = s.index.dayofweek >= 5
    moved = s[we].groupby(lambda x: x + pd.Timedelta(days=7 - x.dayofweek)).sum(min_count=1)
    out = s[~we].add(moved, fill_value=0.0)
    return out[out.index.dayofweek < 5]


def long_series() -> dict:
    a = pd.read_csv(os.path.join(RES, "survivors_daily_eqrisk.csv"), index_col=0, parse_dates=True)
    b = pd.read_csv(os.path.join(RES, "survivors_daily_eqrisk_ext.csv"), index_col=0, parse_dates=True)
    ser = {"S17b": a["S17b 買い持ち"], "S21": a["S21 H1 ML"], "S23": a["S23 暗号の上昇時"],
           "S68": b["S68 暗号の横断モメンタム"], "S30": b["S30 日本株の横断 ML"], "S34": b["S34 暗号の四半期ベーシス"]}
    s44 = pd.read_csv(os.path.join(FE, "s44-fx-h1-refine-q613", "results", "daily_q613.csv"), index_col=0, parse_dates=True)["S44"]
    ser["S44"] = to_weekday(s44)
    return {k: v.dropna() for k, v in ser.items()}


def _trades_daily(path, rcol, start=None):
    t = pd.read_csv(path)
    if "status" in t: t = t[t["status"] == "closed"]
    t = t.dropna(subset=["exit", rcol])
    d = t.groupby(pd.to_datetime(t["exit"], utc=True).dt.tz_localize(None).dt.normalize())[rcol].sum()
    a = pd.Timestamp(start) if start else d.index.min()
    idx = pd.date_range(a, d.index.max(), freq="D")
    return d.reindex(idx).fillna(0.0)


def forward_series() -> dict:
    f = lambda *p: os.path.join(FWD, *p)
    ser = {}
    rd = lambda p, col, **k: pd.read_csv(p, index_col=0, parse_dates=True, **k)[col]
    ser["S17b"] = rd(f("S17b", "記録", "daily.csv"), "net")
    ser["S23"] = rd(f("S23", "記録", "daily.csv"), "合成")
    ser["S30"] = rd(f("S30", "記録", "daily.csv"), "ls")
    ser["S34"] = rd(f("S34", "記録", "daily.csv"), "コスト後")
    ser["S68"] = rd(f("S68", "記録", "daily.csv"), "net")
    ser["S21"] = _trades_daily(f("S21", "記録", "trades_latest.csv"), "R", "2026-10-26")
    ser["S44"] = _trades_daily(f("S44", "記録", "trades.csv"), "R_fin", "2026-11-02")
    ser["S53"] = _trades_daily(f("S53", "記録", "trades.csv"), "R_fin", "2026-11-02")
    return {k: to_weekday(v.dropna()) for k, v in ser.items()}


def sh(x):
    x = x.dropna(); return float(x.mean() / x.std(ddof=1) * np.sqrt(252)) if len(x) > 20 and x.std(ddof=1) > 0 else float("nan")


def ci95(r, n):
    if n < 4 or not np.isfinite(r) or abs(r) >= 1: return [float("nan")] * 2
    z = np.arctanh(r); h = 1.96 / np.sqrt(n - 3); return [float(np.tanh(z - h)), float(np.tanh(z + h))]


def r3(x): return None if x is None or not np.isfinite(x) else round(float(x), 3)


def pair(x: pd.Series, y: pd.Series, rolling=True) -> dict:
    d = pd.concat([x, y], axis=1, join="inner").dropna(); d.columns = ["a", "b"]; n = len(d)
    out = {"重なり": [str(d.index.min().date()), str(d.index.max().date())] if n else None, "日数": n}
    if n < 4: return out
    c = d["a"].corr(d["b"]); out["日次"] = r3(c); out["日次の95%の幅"] = [r3(v) for v in ci95(c, n)]
    w = d.resample("W-FRI").sum(); m = d.resample("ME").sum()
    out["週次"] = r3(w["a"].corr(w["b"])); out["週の数"] = len(w)
    out["月次"] = r3(m["a"].corr(m["b"])) if len(m) >= 6 else None; out["月の数"] = len(m)
    act = d[(d["a"] != 0) & (d["b"] != 0)]
    out["両方が動いた日"] = len(act); out["両方が動いた日の相関"] = r3(act["a"].corr(act["b"])) if len(act) >= 10 else None
    # 悪い日の重なり（0 の日が多い系列は、動いた日の中で下位 10% を取る）
    def bad(s):
        nz = s[s != 0]; return s <= nz.quantile(TAIL) if len(nz) >= 20 else pd.Series(False, index=s.index)
    ba, bb = bad(d["a"]), bad(d["b"])
    if ba.sum() >= 5 and bb.sum() >= 5:
        sd = d.std(ddof=1)
        out["Aの悪い日にBも悪い割合"] = r3((ba & bb).sum() / ba.sum()); out["Bの悪い日にAも悪い割合"] = r3((ba & bb).sum() / bb.sum())
        out["Aの悪い日のBの平均（σ）"] = r3(d.loc[ba, "b"].mean() / sd["b"]); out["Bの悪い日のAの平均（σ）"] = r3(d.loc[bb, "a"].mean() / sd["a"])
        out["無関係なら"] = TAIL
    if rolling and n >= WIN * 2:
        rc = d["a"].rolling(WIN).corr(d["b"]).dropna()
        out["1年窓の相関"] = {"最小": r3(rc.min()), "最大": r3(rc.max()), "最大の時期": str(rc.idxmax().date()), "直近": r3(rc.iloc[-1])}
    z = d / d.std(ddof=1)
    out["合成Sharpe（等リスク）"] = r3(sh(z.mean(axis=1))); out["単体Sharpe"] = [r3(sh(z["a"])), r3(sh(z["b"]))]
    out["合成−良いほう"] = r3(sh(z.mean(axis=1)) - max(sh(z["a"]), sh(z["b"])))
    return out


def verdict(p: dict) -> str:
    """記述の目安（関門ではない）。"""
    if p.get("日次") is None: return "片方が動いていない"
    cs = [v for v in (p.get("日次"), p.get("週次"), p.get("月次")) if v is not None]
    tail = max([v for v in (p.get("Aの悪い日にBも悪い割合"), p.get("Bの悪い日にAも悪い割合")) if v is not None], default=None)
    rmax = (p.get("1年窓の相関") or {}).get("最大")
    if max(cs) > 0.6: return "近い"
    if min(cs) < -0.6: return "逆向き（打ち消し合う）"
    # 負の相関は打ち消し合いで、分散には良いので「重なる」に数えない
    far = max(cs) < 0.3 and (tail is None or tail <= 0.2) and (rmax is None or rmax < 0.5)
    return "離れている" if far else "中間（どれかの角度で重なる）"


def run(ser: dict, min_ov: int, rolling: bool) -> dict:
    keys = list(ser); res = {}
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            p = pair(ser[a], ser[b], rolling)
            if p["日数"] < min_ov: res[f"{a}×{b}"] = {"日数": p["日数"], "判定": "重なり不足"}; continue
            p["判定"] = verdict(p); res[f"{a}×{b}"] = p
    return res


def matrix_md(ser, res, key):
    ks = list(ser); rows = ["| | " + " | ".join(ks) + " |", "|---" * (len(ks) + 1) + "|"]
    for a in ks:
        cells = []
        for b in ks:
            if a == b: cells.append("—"); continue
            p = res.get(f"{a}×{b}") or res.get(f"{b}×{a}") or {}
            v = p.get(key); cells.append("" if v is None else f"{v:+.2f}")
        rows.append(f"| {a} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def report(A, B, sa, sb):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    L = [f"# 記録中の bot の離れ具合（{now}・記述・関門に使わない）", "",
         "作り方は `離れ具合.py` の先頭。目安: 日次・週次・月次の相関がすべて |0.3| 未満、悪い日の重なりが 20% 以下、"
         "1 年窓の相関の最大が 0.5 未満なら「離れている」。どれかが 0.6 を超えたら「近い」。負の相関は打ち消し合いで分散に効くので「重なる」に数えない（−0.6 未満は「逆向き」）。", "",
         "## A. 検証期間をつないだ長い系列", "",
         "期間: " + "・".join(f"{k} {v.index.min().date()}〜{v.index.max().date()}" for k, v in sa.items()), "",
         "### 日次の相関", matrix_md(sa, A, "日次"), "", "### 週次の相関", matrix_md(sa, A, "週次"), "",
         "### 月次の相関", matrix_md(sa, A, "月次"), "",
         "### 組ごと", "", "| 組 | 判定 | 重なり（日） | 日次（95%の幅） | 両方が動いた日の相関 | 悪い日の重なり A→B／B→A | 1年窓の相関 最小〜最大 | 合成−良いほう（Sharpe） |",
         "|---|---|---|---|---|---|---|---|"]
    for k, p in A.items():
        if p["判定"] == "重なり不足": L.append(f"| {k} | 重なり不足 | {p['日数']} | | | | | |"); continue
        ci = p["日次の95%の幅"]; rw = p.get("1年窓の相関") or {}
        rws = "" if not rw else "{:+.2f}〜{:+.2f}（最大 {}）".format(rw["最小"], rw["最大"], rw["最大の時期"])
        L.append(f"| {k} | {p['判定']} | {p['日数']} | {p['日次']:+.2f}（{ci[0]:+.2f}〜{ci[1]:+.2f}） | "
                 f"{'' if p.get('両方が動いた日の相関') is None else format(p['両方が動いた日の相関'], '+.2f')} | "
                 f"{p.get('Aの悪い日にBも悪い割合', '')}／{p.get('Bの悪い日にAも悪い割合', '')} | "
                 f"{rws} | "
                 f"{'' if p.get('合成−良いほう') is None else format(p['合成−良いほう'], '+.2f')} |")
    L += ["", "## B. デモ記録（短い・参考。相関の幅が広く、これだけでは言い切れない）", "",
          "期間: " + "・".join(f"{k} {v.index.min().date()}〜{v.index.max().date()}（{len(v)} 日）" for k, v in sb.items()), "",
          "### 日次の相関", matrix_md(sb, B, "日次"), "", "| 組 | 日数 | 日次（95%の幅） | 週次（週の数） | 両方が動いた日 |", "|---|---|---|---|---|"]
    for k, p in B.items():
        if p["判定"] == "重なり不足": L.append(f"| {k} | {p['日数']}（重なり不足） | | | |"); continue
        if p.get("日次") is None: L.append(f"| {k} | {p['日数']}（片方が動いていない） | | | |"); continue
        ci = p["日次の95%の幅"]
        wk = "（{} 週・少なすぎる）".format(p["週の数"]) if p["週の数"] < 8 else "{:+.2f}（{} 週）".format(p["週次"], p["週の数"])
        L.append(f"| {k} | {p['日数']} | {p['日次']:+.2f}（{ci[0]:+.2f}〜{ci[1]:+.2f}） | {wk} | {p['両方が動いた日']} |")
    return "\n".join(L) + "\n"


def main():
    warnings.simplefilter("ignore", RuntimeWarning)   # 動いていない期間の 0 割り（相関は空欄になる）
    sa = long_series(); sb = forward_series()
    A = run(sa, MIN_OV, True); B = run(sb, MIN_OV_FWD, False)
    out = {"作成": datetime.datetime.now().isoformat(timespec="minutes"), "A_長い系列": A, "B_デモ記録": B,
           "期間": {"A": {k: [str(v.index.min().date()), str(v.index.max().date())] for k, v in sa.items()},
                    "B": {k: [str(v.index.min().date()), str(v.index.max().date())] for k, v in sb.items()}}}
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, "離れ具合.json"), "w"), ensure_ascii=False, indent=1)
    md = report(A, B, sa, sb); open(os.path.join(RES, "離れ具合.md"), "w").write(md); print(md)


if __name__ == "__main__":
    main()
