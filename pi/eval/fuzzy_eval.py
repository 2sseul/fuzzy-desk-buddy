"""퍼지 추론 평가 — 아두이노 퍼지 엔진(inferMood)을 파이썬으로 똑같이 옮겨서 비교 실험

실험 1. 퍼지 vs 크리스프(같은 규칙, 소속도만 0/1)
   - 사용자가 천천히 다가왔다 멀어지는 상황 + 초음파 센서 잡음(σ=5cm)
   - 지표: 표정 전환 횟수(기분 45/70 경계를 넘나든 횟수), 기분 값의 총 변동량
   - --log 로 파이 센서 기록(logs/sensor_log.csv)을 주면 실제 데이터로도 같은 비교
실험 2. 불확실성 가중 융합 (eval_emotion.py 결과가 있으면)
   - SLM 분류가 틀렸을 때 기분이 잘못된 방향으로 얼마나 끌려가는지: 가중 전 vs 후

사용법: python eval/fuzzy_eval.py [--log logs/sensor_log.csv] [--runs eval/results/emotion_runs.csv]
결과: eval/results/fuzzy_*.csv (+ matplotlib이 있으면 그림 png)
"""
import argparse
import csv
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")


# ---------------- 소속함수 (아두이노와 동일)
def tri(x, a, b, c):
    if x <= a or x >= c:
        return 0.0
    return (x - a) / (b - a) if x <= b else (c - x) / (c - b)


def low(x, a, b):
    return 1.0 if x <= a else 0.0 if x >= b else (b - x) / (b - a)


def high(x, a, b):
    return 0.0 if x <= a else 1.0 if x >= b else (x - a) / (b - a)


def crisp(mu):
    """크리스프 비교군: 소속도가 0.5 이상이면 1, 아니면 0 (같은 규칙, 경계만 딱 자름)"""
    return 1.0 if mu >= 0.5 else 0.0


def memberships(x, fz=True):
    f = (lambda v: v) if fz else crisp
    d, it, di, hu = x["dist"], x["interest"], x["discomfort"], x["hunger"]
    m = {
        "D_near": low(d, 30, 50), "D_mid": tri(d, 30, 60, 100), "D_far": high(d, 70, 100),
        "I_low": low(it, 2, 4), "I_mid": tri(it, 2, 5, 8), "I_high": high(it, 6, 8),
        "C_comfy": low(di, 68, 75), "C_muggy": high(di, 70, 78),
        "H_full": low(hu, 30, 50), "H_hungry": high(hu, 55, 80),
        "A_lonely": high(x.get("away", 0), 60, 300),
    }
    w = x.get("emotion_w", 0.0)
    for k, p in zip(["U_happy", "U_sad", "U_angry", "U_neutral"], x.get("probs", [0, 0, 0, 0])):
        m[k] = p * w
    return {k: f(v) for k, v in m.items()}


def infer_mood(m):
    """아두이노 inferMood()와 같은 규칙 (min-AND, 가중평균 비퇴화)"""
    R = [
        (min(m["I_high"], m["C_comfy"]), 90), (min(m["I_mid"], m["D_near"]), 75),
        (min(m["I_mid"], m["D_mid"]), 60), (min(m["I_mid"], m["D_far"]), 50),
        (min(m["I_low"], m["D_near"]), 50), (min(m["I_low"], m["D_mid"]), 35),
        (min(m["I_low"], m["D_far"]), 15), (min(m["I_high"], m["C_muggy"]), 35),
        (min(m["C_muggy"], m["I_low"]), 20), (m["A_lonely"], 15),
        (min(m["H_full"], m["I_mid"]), 80), (m["H_hungry"], 15),
        (m["U_happy"], 95), (min(m["U_sad"], m["D_near"]), 30), (m["U_sad"], 35),
        (m["U_angry"], 20), (m["U_neutral"], 55),
    ]
    num = sum(w * o for w, o in R)
    den = sum(w for w, _ in R)
    return num / den if den > 0 else 50.0


def face(mood):
    return 2 if mood >= 70 else 1 if mood >= 45 else 0


def run_series(inputs, fz):
    mood, out = 60.0, []
    for x in inputs:
        mood = mood * 0.7 + infer_mood(memberships(x, fz)) * 0.3   # 아두이노와 같은 EMA
        out.append(mood)
    return out


def metrics(series):
    switches = sum(face(a) != face(b) for a, b in zip(series, series[1:]))
    tv = sum(abs(a - b) for a, b in zip(series, series[1:]))
    return switches, tv


# ---------------- 실험 1-a: 다가왔다 멀어지기 (모의)
def approach_scenario(seed=0, noise=5.0):
    random.seed(seed)
    xs = []
    for t in range(240):                         # 1초 간격, 4분
        if t < 60:
            d = 150
        elif t < 120:
            d = 150 - (t - 60) * 2.2             # 150cm → 18cm 로 천천히 다가옴
        elif t < 180:
            d = 18 + (t - 120) * 2.2             # 다시 멀어짐
        else:
            d = 150
        xs.append({"dist": max(2, d + random.gauss(0, noise)), "interest": 5, "discomfort": 70,
                   "hunger": 30, "t": t, "true_dist": d})
    return xs


def load_log(path):
    xs = []
    for r in csv.DictReader(open(path, encoding="utf-8")):
        try:
            xs.append({"dist": float(r["dist_cm"]), "interest": float(r["interest"]),
                       "discomfort": float(r.get("discomfort") or 70), "hunger": float(r.get("hunger") or 30)})
        except (KeyError, ValueError):
            pass
    return xs


# ---------------- 실험 2: 불확실성 가중
def uncertainty_experiment(runs_path):
    """SLM 분류 결과가 기분을 정답 감정 쪽으로 얼마나 '도왔는지/망쳤는지'를 가중 전후로 비교.
    정답 감정이 원하는 기분 목표: happy 95, sad 35, angry 20, neutral 55
    효과 = |감정 없을 때 기분 - 목표| - |감정 반영 후 기분 - 목표|
      (+면 목표에 가까워짐 = 도움, -면 멀어짐 = 해로움)
    분류가 맞았을 때의 도움과, 틀렸을 때의 해로움을 따로 평균."""
    target = {"happy": 95, "sad": 35, "angry": 20, "neutral": 55}
    base_in = {"dist": 60, "interest": 5, "discomfort": 70, "hunger": 30}
    base = infer_mood(memberships(dict(base_in)))
    rows = list(csv.DictReader(open(runs_path, encoding="utf-8")))
    res = []
    for r in rows:
        probs = [float(r[k]) for k in ["happy", "sad", "angry", "neutral"]]
        c = float(r["certainty"])
        tgt = target[r["gold"]]
        for mode, w in (("no_weight", 1.0), ("certainty_weight", c)):
            m = infer_mood(memberships(dict(base_in, probs=probs, emotion_w=w)))
            res.append({"key": (r["set"], r["model"], r["prompt"]), "mode": mode,
                        "correct": r["gold"] == r["pred"], "effect": abs(base - tgt) - abs(m - tgt)})
    summary = []
    for k in sorted({x["key"] for x in res}):
        for mode in ("no_weight", "certainty_weight"):
            for corr in (True, False):
                v = [x["effect"] for x in res if x["key"] == k and x["mode"] == mode and x["correct"] == corr]
                if v:
                    summary.append({"set": k[0], "model": k[1], "prompt": k[2], "mode": mode,
                                    "classified": "correct" if corr else "wrong", "n": len(v),
                                    "mood_effect_mean": round(sum(v) / len(v), 2)})
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", help="파이 센서 기록 (logs/sensor_log.csv)")
    ap.add_argument("--runs", default=os.path.join(OUT, "emotion_runs.csv"))
    ap.add_argument("--trials", type=int, default=20)
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    rows = []
    for seed in range(args.trials):
        xs = approach_scenario(seed)
        for fz in (True, False):
            s, tv = metrics(run_series(xs, fz))
            rows.append({"scenario": "approach_noise5cm", "seed": seed, "method": "fuzzy" if fz else "crisp",
                         "face_switches": s, "total_variation": round(tv, 1)})
    if args.log and os.path.exists(args.log):
        xs = load_log(args.log)
        for fz in (True, False):
            s, tv = metrics(run_series(xs, fz))
            rows.append({"scenario": f"real_log_{len(xs)}s", "seed": 0, "method": "fuzzy" if fz else "crisp",
                         "face_switches": s, "total_variation": round(tv, 1)})
    with open(os.path.join(OUT, "fuzzy_vs_crisp.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("[실험 1] 퍼지 vs 크리스프 (같은 규칙)")
    for scen in sorted({r["scenario"] for r in rows}):
        for meth in ("fuzzy", "crisp"):
            sel = [r for r in rows if r["scenario"] == scen and r["method"] == meth]
            sw = sum(r["face_switches"] for r in sel) / len(sel)
            tv = sum(r["total_variation"] for r in sel) / len(sel)
            print(f"  {scen:22s} {meth:6s} 표정 전환 {sw:5.1f}회  기분 총변동 {tv:7.1f}")

    if os.path.exists(args.runs):
        summ = uncertainty_experiment(args.runs)
        with open(os.path.join(OUT, "uncertainty_weighting.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(summ[0].keys()))
            w.writeheader()
            w.writerows(summ)
        print("[실험 2] 불확실성 가중: 기분을 정답 쪽으로 옮긴 정도 (+도움 / -해로움)")
        for s in summ:
            print(f"  {s['set']:5s} {s['model']:14s} {s['prompt']:4s} {s['mode']:17s} "
                  f"{s['classified']:7s} {s['mood_effect_mean']:+6.2f} (n={s['n']})")
    else:
        print("[실험 2] emotion_runs.csv 가 없어 건너뜀 (eval_emotion.py 먼저 실행)")

    try:   # 그림 (matplotlib 있으면)
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        xs = approach_scenario(0)
        f_s, c_s = run_series(xs, True), run_series(xs, False)
        fig, ax = plt.subplots(2, 1, figsize=(8, 5), sharex=True)
        ax[0].plot([x["dist"] for x in xs], color="#999", lw=1, label="measured")
        ax[0].plot([x["true_dist"] for x in xs], color="#333", lw=1.5, label="true")
        ax[0].set_ylabel("distance (cm)")
        ax[0].legend(loc="upper right")
        ax[1].plot(f_s, color="#2a6fdb", lw=2, label=f"fuzzy ({metrics(f_s)[0]} face switches)")
        ax[1].plot(c_s, color="#e0533d", lw=1.5, label=f"crisp ({metrics(c_s)[0]} face switches)")
        for y in (45, 70):
            ax[1].axhline(y, color="#bbb", ls="--", lw=1)
        ax[1].set_ylabel("mood")
        ax[1].set_xlabel("time (s)")
        ax[1].legend(loc="upper right")
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "fuzzy_vs_crisp.png"), dpi=150)
        print("그림 저장: eval/results/fuzzy_vs_crisp.png")
    except ImportError:
        pass


if __name__ == "__main__":
    main()
