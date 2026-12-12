#!/bin/bash
# 맥(애플 실리콘)에서 qwen2.5-0.5B 감정 분류 LoRA 파인튜닝 + 전/후 평가
# 사용법: bash ~/Desktop/fuzzy-desk-buddy/finetune/run_mac.sh
#
# 아나콘다 파이썬에는 MPICH가 들어 있어서 MLX가 학습을 시작할 때 MPI를 잘못 잡고 멈춤(Abort trap).
# 그래서 아나콘다와 분리된 독립 파이썬 가상환경(~/.venvs/mlx)을 uv로 만들어 거기서 실행함.
set -e
cd "$(dirname "$0")/.."
VENV="$HOME/.venvs/mlx"

if [ ! -x "$VENV/bin/python" ]; then
  echo "== 0. MLX 전용 가상환경 만들기 (처음 한 번, 1~2분)"
  if ! command -v uv >/dev/null 2>&1; then
    /opt/anaconda3/bin/python -m pip install -q uv
    UV=/opt/anaconda3/bin/uv
  else
    UV=uv
  fi
  # --python-preference only-managed: 아나콘다가 아닌 독립 실행형 파이썬을 내려받아 사용
  $UV venv --python 3.12 --python-preference only-managed "$VENV"
  VIRTUAL_ENV="$VENV" $UV pip install -q "mlx-lm>=0.20"
fi
PY="$VENV/bin/python"
# 혹시 남아 있는 아나콘다 라이브러리 경로가 끼어들지 않게
unset DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH CONDA_PREFIX
echo "== 파이썬: $PY"

echo "== 1. 학습 데이터 만들기 (KOTE 4감정, 평가셋과 겹치지 않음)"
$PY finetune/prepare_mlx.py

if ! grep -q "Qwen2.5-0.5B-Instruct,kote" finetune/results.csv 2>/dev/null; then
  echo "== 2. 파인튜닝 전 평가"
  $PY finetune/eval_mlx.py --model Qwen/Qwen2.5-0.5B-Instruct
else
  echo "== 2. 파인튜닝 전 평가는 이미 있음 (finetune/results.csv)"
fi

echo "== 3. LoRA 파인튜닝 (약 5~15분)"
"$VENV/bin/mlx_lm.lora" --model Qwen/Qwen2.5-0.5B-Instruct --train --data finetune/data \
    --iters 600 --batch-size 8 --learning-rate 1e-4 --num-layers 16 --mask-prompt \
    --adapter-path finetune/adapters --steps-per-eval 100

echo "== 4. 파인튜닝 후 평가"
$PY finetune/eval_mlx.py --model Qwen/Qwen2.5-0.5B-Instruct --adapter finetune/adapters

echo
echo "결과: finetune/results.csv"
cat finetune/results.csv
