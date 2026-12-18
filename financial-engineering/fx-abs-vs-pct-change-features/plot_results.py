"""results/日次リターン_<stamp>.parquet から累積リターンの図を描く。python plot_results.py <stamp>"""
import sys, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams["font.family"] = "Hiragino Sans"
st = sys.argv[1]; r = pd.read_parquet(f"results/日次リターン_{st}.parquet")
col = {"A_値幅": "#d1495b", "B_％": "#2e86ab", "C_両方": "#6a994e"}
fig, axs = plt.subplots(2, 2, figsize=(14, 8), sharex=True)
for i, sym in enumerate(["USDJPY", "EURUSD"]):
    for j, m in enumerate(["logit", "lgbm"]):
        ax = axs[i, j]
        for k, c in col.items():
            ax.plot(r[f"{sym}/{m}/{k}"].cumsum() * 100, color=c, lw=1.2, label=k)
        ax.axhline(0, color="k", lw=0.6); ax.axvline(pd.Timestamp("2017-01-01"), color="gray", ls=":", lw=1)
        ax.set_title(f"{sym} ・ {'ロジスティック回帰' if m=='logit' else 'LightGBM'}", loc="left"); ax.grid(alpha=.25)
        ax.set_ylabel("累積リターン（％・単純和・コスト前）")
axs[0, 0].legend()
fig.suptitle("翌日の向きを当てる戦略（2008–2026 ウォークフォワード）：特徴量＝前日比の 値幅 / ％ / 両方（点線＝前半と後半の境）")
fig.tight_layout(); fig.savefig(f"results/累積リターン_{st}.png", dpi=120)
