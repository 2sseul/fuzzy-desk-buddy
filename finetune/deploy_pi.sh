#!/bin/bash
# 파인튜닝한 0.5B 모델을 파이의 Ollama에 올리고, 파이 CPU에서 같은 평가셋으로 측정
# 사용법: bash ~/Desktop/fuzzy-desk-buddy/finetune/deploy_pi.sh [파이 사용자@주소]
set -e
cd "$(dirname "$0")/.."
PI="${1:-kim@kim.local}"
VENV="$HOME/.venvs/mlx"
unset DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH CONDA_PREFIX

echo "== 1. LoRA를 원본 모델에 합치기 (맥)"
rm -rf finetune/fused
"$VENV/bin/mlx_lm.fuse" --model Qwen/Qwen2.5-0.5B-Instruct --adapter-path finetune/adapters \
    --save-path finetune/fused
du -sh finetune/fused

echo "== 2. 파이로 복사 (약 1GB, 와이파이에 따라 1~5분)"
ssh "$PI" 'rm -rf ~/buddy-emo && mkdir -p ~/buddy-emo'
scp -q finetune/fused/* "$PI":~/buddy-emo/
scp -q pi/buddy_pi.py "$PI":~/pi/
scp -q -r pi/eval "$PI":~/pi/

echo "== 3. 파이 Ollama에 등록 (4비트 양자화) + 평가 (약 10분)"
ssh -t "$PI" 'set -e
cd ~/buddy-emo
printf "FROM .\nPARAMETER temperature 0\n" > Modelfile
ollama create buddy-emo -f Modelfile --quantize q4_K_M
rm -rf ~/buddy-emo
sudo systemctl stop buddy
cd ~/pi && ~/buddy-venv/bin/python eval/eval_emotion.py --models buddy-emo --prompts zero
sudo systemctl start buddy'

echo "== 4. 결과 가져오기"
scp -q -r "$PI":~/pi/eval/results pi/eval/
echo "완료: pi/eval/results/emotion_summary.csv"
