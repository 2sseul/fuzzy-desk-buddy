import csv, collections
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
for f in ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]:
    fm.fontManager.addfont(f)
plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["axes.unicode_minus"] = False
NAVY, SKY, PINK, GRAY = "#1F3A68", "#6FA8DC", "#E9799A", "#9AA3AE"
L = ["happy", "sad", "angry", "neutral"]; KO = {"happy": "기쁨", "sad": "슬픔", "angry": "화남", "neutral": "중립"}
S = list(csv.DictReader(open("emotion_summary.csv")))
R = list(csv.DictReader(open("emotion_runs.csv")))
cfgs = [("qwen2.5:0.5b", "zero"), ("qwen2.5:0.5b", "few"), ("qwen2.5:1.5b", "zero"), ("qwen2.5:1.5b", "few"),
        ("buddy-emo", "zero"), ("mac", "zero")]
def name(m, p):
    if m == "buddy-emo": return "0.5B LoRA\n파이(GGUF 8bit)"
    if m == "mac": return "0.5B LoRA\n맥 협업(MLX)"
    return f"{m.split(':')[1].upper()}\n{'예시 없음' if p=='zero' else '예시 7개'}"
get = lambda s, m, p, k: float(next(r[k] for r in S if r["set"] == s and r["model"] == m and r["prompt"] == p))

# 1. 정확도 / F1 막대
fig, axes = plt.subplots(1, 2, figsize=(13, 4.2), sharey=True)
for ax, (s, title) in zip(axes, [("kote", "KOTE 평가셋 (160문장)"), ("buddy", "펫 대화 평가셋 (80문장)")]):
    x = range(len(cfgs)); w = 0.38
    acc = [get(s, m, p, "accuracy") for m, p in cfgs]; f1 = [get(s, m, p, "macro_f1") for m, p in cfgs]
    b1 = ax.bar([i - w/2 for i in x], acc, w, color=NAVY, label="정확도")
    b2 = ax.bar([i + w/2 for i in x], f1, w, color=SKY, label="macro-F1")
    for b in list(b1) + list(b2):
        ax.text(b.get_x() + b.get_width()/2, b.get_height() + 0.01, f"{b.get_height():.2f}", ha="center", fontsize=9)
    ax.axhline(0.25, color=GRAY, ls="--", lw=1, label="찍기 수준(0.25)"); ax.axvspan(3.5, 5.5, color="#FFF3D6", zorder=0)
    ax.set_xticks(list(x)); ax.set_xticklabels([name(m, p) for m, p in cfgs], fontsize=8)
    ax.set_title(title, fontsize=11); ax.set_ylim(0, 0.8); ax.spines[["top", "right"]].set_visible(False)
axes[0].set_ylabel("점수"); axes[0].legend(frameon=False)
fig.tight_layout(); fig.savefig("fig_accuracy.png", dpi=180); plt.close(fig)

# 2. 정확도 vs 지연시간 (두 세트 합산 가중평균)
fig, ax = plt.subplots(figsize=(7, 4.4))
for (m, p), col in zip(cfgs, [GRAY, SKY, PINK, NAVY, "#C9A227", "#2E9E6A"]):
    acc = (get("kote", m, p, "accuracy") * 160 + get("buddy", m, p, "accuracy") * 80) / 240
    lat = (get("kote", m, p, "latency_mean_s") * 160 + get("buddy", m, p, "latency_mean_s") * 80) / 240
    ax.scatter(lat, acc, s=140, color=col, zorder=3)
    ax.annotate(name(m, p).replace("\n", " "), (lat, acc), xytext=(8, -4), textcoords="offset points", fontsize=9)
ax.axhline(0.25, color=GRAY, ls="--", lw=1)
ax.set_xlabel("문장당 지연시간 (초, 파이 서버 기준 · 맥 협업은 왕복 포함)"); ax.set_ylabel("정확도 (240문장)")
ax.set_xlim(0, 6.5); ax.set_ylim(0.15, 0.75); ax.spines[["top", "right"]].set_visible(False)
ax.set_title("모델 크기·프롬프트별 정확도와 지연시간", fontsize=11)
fig.tight_layout(); fig.savefig("fig_latency.png", dpi=180); plt.close(fig)

# 3. 혼동행렬 (1.5B 예시 7개, 240문장)
sel = [r for r in R if r["model"] == "qwen2.5:1.5b" and r["prompt"] == "few"]
M = [[sum(1 for r in sel if r["gold"] == g and r["pred"] == p) for p in L] for g in L]
fig, ax = plt.subplots(figsize=(4.6, 4))
im = ax.imshow(M, cmap="Blues")
for i in range(4):
    for j in range(4):
        ax.text(j, i, M[i][j], ha="center", va="center", color="white" if M[i][j] > 30 else "#222", fontsize=11)
ax.set_xticks(range(4)); ax.set_xticklabels([KO[l] for l in L]); ax.set_yticks(range(4)); ax.set_yticklabels([KO[l] for l in L])
ax.set_xlabel("예측"); ax.set_ylabel("정답"); ax.set_title("혼동행렬 (1.5B, 예시 7개, 240문장)", fontsize=11)
fig.tight_layout(); fig.savefig("fig_confusion.png", dpi=180); plt.close(fig)
recall = {KO[g]: round(M[i][i] / sum(M[i]), 2) for i, g in enumerate(L)}
print("1.5B few recall", recall)

# 4. 확신도 분포 (맞음 vs 틀림)
ok = [float(r["certainty"]) for r in sel if r["gold"] == r["pred"]]
bad = [float(r["certainty"]) for r in sel if r["gold"] != r["pred"]]
fig, ax = plt.subplots(figsize=(6, 3.6))
bins = [i / 10 for i in range(11)]
ax.hist(ok, bins=bins, alpha=0.75, color=NAVY, label=f"정답 (n={len(ok)}, 평균 {sum(ok)/len(ok):.2f})")
ax.hist(bad, bins=bins, alpha=0.65, color=PINK, label=f"오답 (n={len(bad)}, 평균 {sum(bad)/len(bad):.2f})")
ax.set_xlabel("확신도 c = 1 − H(p)/ln4"); ax.set_ylabel("문장 수"); ax.legend(frameon=False)
ax.set_title("SLM 출력 확률의 확신도: 오답일 때 오히려 높음 (보정 안 됨)", fontsize=10.5)
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig("fig_certainty.png", dpi=180); plt.close(fig)

# 5. 퍼지 vs 크리스프
F = list(csv.DictReader(open("fuzzy_vs_crisp.csv")))
def avg(scen_prefix, meth, key):
    v = [float(r[key]) for r in F if r["scenario"].startswith(scen_prefix) and r["method"] == meth]
    return sum(v) / len(v)
fig, axes = plt.subplots(1, 2, figsize=(8, 3.6))
for ax, key, title in zip(axes, ["face_switches", "total_variation"], ["표정 전환 횟수", "기분 값 총변동"]):
    groups = [("approach", "시뮬레이션\n(잡음 ±5cm, 20회)"), ("real_log", "실제 센서 기록\n(1,372초)")]
    for i, (pre, lab) in enumerate(groups):
        fz, cr = avg(pre, "fuzzy", key), avg(pre, "crisp", key)
        ax.bar(i - 0.2, cr, 0.38, color=GRAY, label="크리스프" if i == 0 else None)
        ax.bar(i + 0.2, fz, 0.38, color=NAVY, label="퍼지" if i == 0 else None)
        ax.text(i - 0.2, cr, f"{cr:.1f}", ha="center", va="bottom", fontsize=9)
        ax.text(i + 0.2, fz, f"{fz:.1f}\n({(fz-cr)/cr*100:+.0f}%)", ha="center", va="bottom", fontsize=9)
    ax.set_xticks([0, 1]); ax.set_xticklabels([g[1] for g in groups], fontsize=9)
    ax.set_title(title, fontsize=11); ax.spines[["top", "right"]].set_visible(False)
    ax.margins(y=0.25)
axes[0].legend(frameon=False)
fig.tight_layout(); fig.savefig("fig_fuzzy.png", dpi=180); plt.close(fig)
print("done")

# 6. 대체(failover) 시간
FO = list(csv.DictReader(open("failover.csv")))
cases = [("mac_alive", "맥 정상"), ("mac_app_closed", "맥 앱 꺼짐\n(연결 거부)"), ("mac_unreachable", "맥 잠자기·\n와이파이 끊김")]
fig, ax = plt.subplots(figsize=(6.4, 3.8))
for i, (c, lab) in enumerate(cases):
    sel = [r for r in FO if r["case"] == c]
    if not sel: continue
    first = float(sel[0]["latency_s"]); rest = sum(float(r["latency_s"]) for r in sel[1:]) / (len(sel) - 1)
    ax.bar(i - 0.2, first, 0.38, color=PINK, label="끊긴 직후 첫 요청" if i == 1 else None)
    ax.bar(i + 0.2, rest, 0.38, color=NAVY, label="이후 요청 평균" if i == 1 else None)
    ax.text(i - 0.2, first, f"{first:.2f}s\n({sel[0]['backend']})", ha="center", va="bottom", fontsize=8)
    ax.text(i + 0.2, rest, f"{rest:.2f}s\n({sel[-1]['backend']})", ha="center", va="bottom", fontsize=8)
ax.set_xticks(range(3)); ax.set_xticklabels([c[1] for c in cases], fontsize=9)
ax.set_ylabel("판정 지연시간 (초)"); ax.margins(y=0.25); ax.legend(frameon=False, loc="upper left")
ax.set_title("맥 협업 추론과 파이 자동 대체", fontsize=11); ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig("fig_failover.png", dpi=180); plt.close(fig)
print("failover fig done")
