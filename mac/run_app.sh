#!/bin/bash
# 버디 채팅 앱 실행기 (Buddy Chat.app/Contents/MacOS/run)
# 1) 맥 감정 판정 가속기(MLX 서버)가 꺼져 있으면 백그라운드로 켬  2) 채팅 창 실행
HOST="kim.local"
HERE="$(cd "$(dirname "$0")/../Resources" && pwd)"
REPO="$HOME/Desktop/fuzzy-desk-buddy"
if [ -x "$HOME/.venvs/mlx/bin/mlx_lm.server" ] && [ -d "$REPO/finetune/adapters" ] \
   && ! curl -s -m 1 http://127.0.0.1:8080/v1/models >/dev/null; then
  (env -u DYLD_LIBRARY_PATH -u CONDA_PREFIX nohup "$HOME/.venvs/mlx/bin/mlx_lm.server" \
      --model Qwen/Qwen2.5-0.5B-Instruct --adapter-path "$REPO/finetune/adapters" \
      --host 0.0.0.0 --port 8080 > "$HOME/Library/Logs/buddy-accel.log" 2>&1 &)
fi
for p in /opt/anaconda3/bin/python "$HOME/anaconda3/bin/python" "$HOME/opt/anaconda3/bin/python" \
         "$HOME/miniconda3/bin/python" /opt/miniconda3/bin/python /opt/homebrew/bin/python3 \
         /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if [ -x "$p" ] && "$p" -c "import tkinter" 2>/dev/null; then
    exec "$p" "$HERE/buddy_chat.py" "$HOST"
  fi
done
osascript -e 'display alert "버디 채팅" message "tkinter가 있는 파이썬을 찾지 못했어요."'
