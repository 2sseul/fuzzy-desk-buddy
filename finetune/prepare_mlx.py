"""(선택) 맥(애플 실리콘)에서 MLX로 qwen2.5-0.5B를 감정 분류용으로 LoRA 파인튜닝하기 위한 데이터 준비.

입력: pi/eval/data/kote_train.csv  (build_kote.py 로 만든 KOTE 4클래스 학습셋, 평가셋과 겹치지 않음)
출력: finetune/data/train.jsonl, valid.jsonl  (MLX-LM chat 형식)
프롬프트는 파이에서 쓰는 '예시 없는 프롬프트'와 같고, 정답은 정답 감정 0.85 / 나머지 0.05 인 JSON.

이후 순서 (맥 터미널):
  pip install mlx-lm
  python finetune/prepare_mlx.py
  python -m mlx_lm.lora --model Qwen/Qwen2.5-0.5B-Instruct --train --data finetune/data \
              --iters 600 --batch-size 8 --learning-rate 1e-4 --adapter-path finetune/adapters
  python -m mlx_lm.fuse --model Qwen/Qwen2.5-0.5B-Instruct --adapter-path finetune/adapters --save-path finetune/fused
  # 파이 Ollama용 GGUF 변환은 llama.cpp 의 convert_hf_to_gguf.py 로 진행 후 ollama create
"""
import csv
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "pi", "eval", "data", "kote_train.csv")
PROMPT = ("너는 한국어 말투에서 감정을 읽는 분류기야.\n"
          "문장을 말한 사람의 감정을 happy(기쁨), sad(슬픔), angry(화남), neutral(중립) 확률로 나눠.\n"
          "네 값의 합은 1, 다른 말 없이 JSON만 출력해. 형식: "
          "{\"happy\": 0.0, \"sad\": 0.0, \"angry\": 0.0, \"neutral\": 0.0}\n\n문장: \"%s\" ->")


def target(label):
    return json.dumps({k: (0.85 if k == label else 0.05) for k in ["happy", "sad", "angry", "neutral"]})


def main():
    rows = list(csv.DictReader(open(SRC, encoding="utf-8")))
    random.seed(7)
    random.shuffle(rows)
    n_val = max(50, len(rows) // 10)
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    for name, part in (("valid", rows[:n_val]), ("train", rows[n_val:])):
        with open(os.path.join(HERE, "data", f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for r in part:
                msg = {"messages": [{"role": "user", "content": PROMPT % r["text"]},
                                    {"role": "assistant", "content": target(r["label"])}]}
                f.write(json.dumps(msg, ensure_ascii=False) + "\n")
        print(name, len(part))


if __name__ == "__main__":
    main()
