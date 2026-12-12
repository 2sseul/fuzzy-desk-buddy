"""감정 분류 평가 (라즈베리파이에서 실행)

모델 크기 × 프롬프트 방식(zero: 설명만 / few: 예시 7개) × 평가셋(kote: 공개 데이터, buddy: 펫 대화 문장)
조합마다 정확도, macro-F1, 지연시간(평균/95%), 확신도(정답일 때 vs 오답일 때)를 측정.

사용법 (파이, ~/pi 에서):
  source ~/buddy-venv/bin/activate
  ollama pull qwen2.5:0.5b            # 비교할 모델 미리 받기
  python eval/eval_emotion.py                                  # 기본: 0.5b, 1.5b × zero, few × kote, buddy
  python eval/eval_emotion.py --models qwen2.5:1.5b --limit 20 # 빠르게 맛보기
  python eval/eval_emotion.py --models mac --prompts zero      # 맥 협업 추론(파인튜닝 0.5B) 평가
결과: eval/results/emotion_runs.csv (문장별), eval/results/emotion_summary.csv (조합별)
※ 채팅 서버(buddy 서비스)와 동시에 돌리면 지연시간이 섞이므로 측정 중엔 멈춰두는 걸 권장:
   sudo systemctl stop buddy   (끝나면 start)
"""
import argparse
import csv
import math
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import buddy_pi  # noqa: E402

LABELS = buddy_pi.LABELS
PROMPTS = {"zero": buddy_pi.ZERO_SHOT_PROMPT, "few": buddy_pi.PROMPT}


def certainty(p):
    h = -sum(q * math.log(q) for q in p if q > 1e-4)
    return max(0.0, 1 - h / math.log(4))


def macro_f1(gold, pred):
    f1s = []
    for c in LABELS:
        tp = sum(g == c and p == c for g, p in zip(gold, pred))
        fp = sum(g != c and p == c for g, p in zip(gold, pred))
        fn = sum(g == c and p != c for g, p in zip(gold, pred))
        prec = tp / (tp + fp) if tp + fp else 0
        rec = tp / (tp + fn) if tp + fn else 0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0)
    return sum(f1s) / len(f1s)


def load_set(name, limit):
    rows = list(csv.DictReader(open(os.path.join(HERE, "data", f"{name}_eval.csv"), encoding="utf-8")))
    if limit:   # 클래스별로 고르게 자르기
        per = max(1, limit // 4)
        out, cnt = [], {}
        for r in rows:
            if cnt.get(r["label"], 0) < per:
                out.append(r)
                cnt[r["label"]] = cnt.get(r["label"], 0) + 1
        rows = out
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="qwen2.5:0.5b,qwen2.5:1.5b")
    ap.add_argument("--prompts", default="zero,few")
    ap.add_argument("--sets", default="kote,buddy")
    ap.add_argument("--limit", type=int, default=0, help="세트당 문장 수 제한 (0=전부)")
    args = ap.parse_args()
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    runs_path = os.path.join(HERE, "results", "emotion_runs.csv")
    new = not os.path.exists(runs_path)
    runs_f = open(runs_path, "a", newline="", encoding="utf-8")
    rw = csv.writer(runs_f)
    if new:
        rw.writerow(["set", "model", "prompt", "text", "gold", "pred"] + LABELS + ["certainty", "latency_s"])

    summary = []
    for model in args.models.split(","):
        # 모델을 메모리에 올려 두고 시작 (첫 로딩 시간은 측정에서 제외)
        if model == "mac":
            buddy_pi.ACCEL.classify("안녕")
        else:
            buddy_pi.classify("안녕", model)
        for pname in args.prompts.split(","):
            for sname in args.sets.split(","):
                rows = load_set(sname, args.limit)
                gold, pred, lat, cert_ok, cert_bad = [], [], [], [], []
                for i, r in enumerate(rows, 1):
                    if model == "mac":   # 맥 MLX 서버의 파인튜닝 0.5B (finetune/serve_mac.sh)
                        probs, latency = buddy_pi.ACCEL.classify(r["text"])
                    else:
                        probs, latency = buddy_pi.classify(r["text"], model, PROMPTS[pname])
                    p = LABELS[max(range(4), key=lambda k: probs[k])]
                    c = certainty(probs)
                    gold.append(r["label"]); pred.append(p); lat.append(latency)
                    (cert_ok if p == r["label"] else cert_bad).append(c)
                    rw.writerow([sname, model, pname, r["text"], r["label"], p]
                                + [f"{x:.3f}" for x in probs] + [f"{c:.3f}", f"{latency:.2f}"])
                    runs_f.flush()
                    print(f"\r  {model} {pname} {sname} {i}/{len(rows)}", end="", flush=True)
                acc = sum(g == p for g, p in zip(gold, pred)) / len(gold)
                lat_sorted = sorted(lat)
                row = {"set": sname, "model": model, "prompt": pname, "n": len(gold),
                       "accuracy": round(acc, 3), "macro_f1": round(macro_f1(gold, pred), 3),
                       "latency_mean_s": round(statistics.mean(lat), 2),
                       "latency_p95_s": round(lat_sorted[int(0.95 * (len(lat) - 1))], 2),
                       "certainty_correct": round(statistics.mean(cert_ok), 3) if cert_ok else "",
                       "certainty_wrong": round(statistics.mean(cert_bad), 3) if cert_bad else ""}
                summary.append(row)
                print(f"\r  {model:14s} {pname:4s} {sname:5s} acc={row['accuracy']:.3f} "
                      f"F1={row['macro_f1']:.3f} 지연={row['latency_mean_s']}s "
                      f"확신도(정답/오답)={row['certainty_correct']}/{row['certainty_wrong']}")
    sum_path = os.path.join(HERE, "results", "emotion_summary.csv")
    new = not os.path.exists(sum_path)
    with open(sum_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        if new:
            w.writeheader()
        w.writerows(summary)
    print(f"\n결과 저장: {runs_path}\n          {sum_path}")


if __name__ == "__main__":
    main()
