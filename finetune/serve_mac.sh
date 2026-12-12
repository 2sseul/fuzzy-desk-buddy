#!/bin/bash
# 맥을 버디의 '감정 판정 가속기'로 켜기: 파인튜닝한 0.5B를 MLX 서버로 같은 와이파이에 공개
# 파이 서버가 10초마다 확인해서, 켜져 있으면 여기서 판정하고 꺼지면 파이가 직접 판정함
# 사용법: bash ~/Desktop/fuzzy-desk-buddy/finetune/serve_mac.sh   (처음 실행 시 '들어오는 연결 허용' 선택)
cd "$(dirname "$0")/.."
unset DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH CONDA_PREFIX
exec "$HOME/.venvs/mlx/bin/mlx_lm.server" --model Qwen/Qwen2.5-0.5B-Instruct \
    --adapter-path "$PWD/finetune/adapters" --host 0.0.0.0 --port 8080
