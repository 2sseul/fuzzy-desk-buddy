#!/bin/bash
# 파인튜닝 모델(finetune/fused)을 GGUF(8비트)로 변환해서 파이 Ollama에 등록하고 평가
# (새 Ollama는 Qwen2 safetensors를 바로 못 읽어서 llama.cpp 변환기로 GGUF를 만듦)
# 사용법: bash ~/Desktop/fuzzy-desk-buddy/finetune/deploy_gguf.sh [파이 사용자@주소]
set -e
cd "$(dirname "$0")/.."
PI="${1:-kim@kim.local}"
VENV="$HOME/.venvs/mlx"
LCPP="$HOME/.cache/llama.cpp"
unset DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH CONDA_PREFIX

echo "== 1. llama.cpp 변환기 준비 (처음 한 번, 2~5분)"
if [ ! -d "$LCPP" ]; then
  git clone --depth 1 https://github.com/ggml-org/llama.cpp "$LCPP"
fi
UV=$(command -v uv || echo /opt/anaconda3/bin/uv)
"$UV" pip install -q --python "$VENV/bin/python" -r "$LCPP/requirements/requirements-convert_hf_to_gguf.txt"

echo "== 2. GGUF 변환 (8비트 q8_0)"
[ -d finetune/fused ] || "$VENV/bin/mlx_lm.fuse" --model Qwen/Qwen2.5-0.5B-Instruct \
    --adapter-path finetune/adapters --save-path finetune/fused
# 합친 모델의 tokenizer_config.json 은 새 형식이라 변환기(구버전 transformers)가 못 읽음.
# LoRA는 토크나이저를 바꾸지 않으므로 원본 Qwen2.5-0.5B-Instruct 토크나이저 파일로 덮어씀.
SNAP=$(ls -d "$HOME"/.cache/huggingface/hub/models--Qwen--Qwen2.5-0.5B-Instruct/snapshots/*/ | head -1)
for f in tokenizer.json tokenizer_config.json vocab.json merges.txt; do
  [ -f "$SNAP/$f" ] && cp -L "$SNAP/$f" finetune/fused/
done
"$VENV/bin/python" "$LCPP/convert_hf_to_gguf.py" finetune/fused --outtype q8_0 \
    --outfile finetune/buddy-emo-q8_0.gguf
ls -lh finetune/buddy-emo-q8_0.gguf

# 맥에서 학습·평가할 때 쓴 것과 같은 대화 형식 (Qwen2.5 기본 system 문장 포함)
cat > finetune/Modelfile <<'MF'
FROM ./buddy-emo-q8_0.gguf
SYSTEM "You are Qwen, created by Alibaba Cloud. You are a helpful assistant."
TEMPLATE """<|im_start|>system
{{ .System }}<|im_end|>
<|im_start|>user
{{ .Prompt }}<|im_end|>
<|im_start|>assistant
"""
PARAMETER stop "<|im_end|>"
PARAMETER temperature 0
MF

echo "== 3. 파이로 복사 + Ollama 등록 + 평가 (약 15분)"
ssh "$PI" 'rm -rf ~/buddy-emo && mkdir -p ~/buddy-emo'
scp -q finetune/buddy-emo-q8_0.gguf finetune/Modelfile "$PI":~/buddy-emo/
ssh -t "$PI" 'set -e
cd ~/buddy-emo && ollama create buddy-emo -f Modelfile && rm -rf ~/buddy-emo
sudo systemctl stop buddy
cd ~/pi && ~/buddy-venv/bin/python eval/eval_emotion.py --models buddy-emo --prompts zero
sudo systemctl start buddy'

echo "== 4. 결과 가져오기"
scp -q -r "$PI":~/pi/eval/results pi/eval/
echo "완료: pi/eval/results/emotion_summary.csv"
