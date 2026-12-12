"""파인튜닝 모델이 맥(MLX)보다 파이(Ollama)에서 낮게 나오는 원인 확인
- Ollama의 JSON 강제 모드(format=json)가 결과를 바꾸는지: 켠 것 vs 끈 것을 같은 문장으로 비교
사용법 (파이): ~/buddy-venv/bin/python eval/diag_finetune.py [--model buddy-emo] [--n 40]
"""
import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import buddy_pi  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--model", default="buddy-emo")
ap.add_argument("--n", type=int, default=40)
args = ap.parse_args()
rows = list(csv.DictReader(open(os.path.join(HERE, "data", "kote_eval.csv"), encoding="utf-8")))
per = args.n // 4
sel, cnt = [], {}
for r in rows:
    if cnt.get(r["label"], 0) < per:
        sel.append(r); cnt[r["label"]] = cnt.get(r["label"], 0) + 1
for mode in (True, False):
    ok, preds = 0, {}
    for r in sel:
        p, _ = buddy_pi.classify(r["text"], args.model, buddy_pi.ZERO_SHOT_PROMPT, json_mode=mode)
        lab = buddy_pi.LABELS[max(range(4), key=lambda k: p[k])]
        ok += lab == r["label"]; preds[lab] = preds.get(lab, 0) + 1
    print(f"JSON 강제 {'켬' if mode else '끔'}: 정확도 {ok/len(sel):.3f}  예측분포 {preds}")
