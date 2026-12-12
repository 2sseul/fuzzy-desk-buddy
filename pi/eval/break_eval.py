"""일어나기 게임: 퍼지가 언제 '쉬자'고 하는지 상황별로 계산해 고정 타이머와 비교.

아두이노 inferBreak()와 같은 소속함수·규칙을 파이썬으로 옮긴 것.
사용법: python eval/break_eval.py  →  eval/results/break_timing.csv
"""
import csv
import os


def tri(x, a, b, c):
    if x <= a or x >= c:
        return 0.0
    return (x - a) / (b - a) if x <= b else (c - x) / (c - b)


def low(x, a, b):
    return 1.0 if x <= a else 0.0 if x >= b else (b - x) / (b - a)


def high(x, a, b):
    return 0.0 if x <= a else 1.0 if x >= b else (x - a) / (b - a)


def urge(sit_min, discomfort, energy, night):
    muggy = high(discomfort, 70, 78)
    e_low = low(energy, 25, 45)
    s_short, s_mid, s_long = low(sit_min, 15, 30), tri(sit_min, 20, 35, 50), high(sit_min, 40, 60)
    rules = [(s_short, .10), (s_mid, .40), (min(s_mid, muggy), .85), (min(s_mid, e_low), .75),
             (min(s_mid, night), .80), (s_long, .95)]
    den = sum(w for w, _ in rules)
    return sum(w * z for w, z in rules) / den if den else 0.0


def first_prompt(discomfort, energy, night, threshold=0.6):
    for tenth in range(0, 1201):
        m = tenth / 10
        if urge(m, discomfort, energy, night) >= threshold:
            return m
    return None


SCENARIOS = [
    ("쾌적 · 활력 높음 · 낮", 66, 70, 0),
    ("쾌적 · 지침 · 낮", 66, 30, 0),
    ("약간 더움 · 활력 높음", 74, 70, 0),
    ("후텁지근 · 활력 높음", 80, 70, 0),
    ("후텁지근 · 지침", 80, 30, 0),
    ("쾌적 · 밤늦게", 66, 70, 1),
]

if __name__ == "__main__":
    os.makedirs("eval/results", exist_ok=True)
    rows = []
    for name, di, en, night in SCENARIOS:
        m = first_prompt(di, en, night)
        rows.append([name, di, en, night, f"{m:.1f}", 50])
        print(f"{name:<18} 불쾌지수 {di}  활력 {en}  밤 {night}  → 퍼지 {m:.1f}분 / 고정 타이머 50분")
    with open("eval/results/break_timing.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["scenario", "discomfort", "energy", "night", "fuzzy_min", "fixed_min"])
        w.writerows(rows)
