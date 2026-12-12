"""맥(MLX)에서 감정 분류 평가 — 파인튜닝 전/후 비교용
사용법:
  python finetune/eval_mlx.py --model Qwen/Qwen2.5-0.5B-Instruct                      # 파인튜닝 전
  python finetune/eval_mlx.py --model Qwen/Qwen2.5-0.5B-Instruct --adapter finetune/adapters   # 파인튜닝 후
결과: finetune/results.csv 에 한 줄씩 추가 (세트별 정확도·macro-F1·맥 기준 지연시간)
※ 파이의 eval_emotion.py 와 같은 평가셋·같은 '예시 없는' 프롬프트를 씀 (파인튜닝 학습 형식과 동일)
"""
import argparse
import csv
import json
import os
import re
import time

from mlx_lm import generate, load

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "pi", "eval", "data")
LABELS = ["happy", "sad", "angry", "neutral"]
PROMPT = ("너는 한국어 말투에서 감정을 읽는 분류기야.\n"
          "문장을 말한 사람의 감정을 happy(기쁨), sad(슬픔), angry(화남), neutral(중립) 확률로 나눠.\n"
          "네 값의 합은 1, 다른 말 없이 JSON만 출력해. 형식: "
          "{\"happy\": 0.0, \"sad\": 0.0, \"angry\": 0.0, \"neutral\": 0.0}\n\n문장: \"%s\" ->")


def parse(text):
    m = re.search(r"\{.*?\}", text, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
        p = [max(0.0, float(d.get(k, 0))) for k in LABELS]
    except (ValueError, TypeError):
        p = [0, 0, 0, 1]
    s = sum(p) or 1
    return [x / s for x in p]


def macro_f1(gold, pred):
    out = []
    for c in LABELS:
        tp = sum(g == c and p == c for g, p in zip(gold, pred))
        fp = sum(g != c and p == c for g, p in zip(gold, pred))
        fn = sum(g == c and p != c for g, p in zip(gold, pred))
        pr = tp / (tp + fp) if tp + fp else 0
        rc = tp / (tp + fn) if tp + fn else 0
        out.append(2 * pr * rc / (pr + rc) if pr + rc else 0)
    return sum(out) / 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    ap.add_argument("--adapter", default=None)
    args = ap.parse_args()
    model, tok = load(args.model, adapter_path=args.adapter)
    tag = os.path.basename(args.model) + (" + LoRA" if args.adapter else "")
    res_path = os.path.join(HERE, "results.csv")
    new = not os.path.exists(res_path)
    with open(res_path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["model", "set", "n", "accuracy", "macro_f1", "latency_mean_s_mac", "pred_counts"])
        for sname in ("kote", "buddy"):
            rows = list(csv.DictReader(open(os.path.join(DATA, f"{sname}_eval.csv"), encoding="utf-8")))
            gold, pred, lat = [], [], []
            for i, r in enumerate(rows, 1):
                msgs = [{"role": "user", "content": PROMPT % r["text"]}]
                prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False)
                t0 = time.time()
                out = generate(model, tok, prompt=prompt, max_tokens=60, verbose=False)
                lat.append(time.time() - t0)
                p = parse(out)
                gold.append(r["label"])
                pred.append(LABELS[max(range(4), key=lambda k: p[k])])
                print(f"\r  {tag} {sname} {i}/{len(rows)}", end="", flush=True)
            acc = sum(g == p for g, p in zip(gold, pred)) / len(gold)
            counts = {c: pred.count(c) for c in LABELS}
            w.writerow([tag, sname, len(gold), round(acc, 3), round(macro_f1(gold, pred), 3),
                        round(sum(lat) / len(lat), 2), json.dumps(counts)])
            print(f"\r  {tag:28s} {sname:5s} acc={acc:.3f} F1={macro_f1(gold, pred):.3f} 예측분포={counts}")


if __name__ == "__main__":
    main()
