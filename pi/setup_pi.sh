#!/bin/bash
# 라즈베리파이 한 번에 세팅: 패키지, Ollama + qwen2.5:1.5b, 파이썬 환경, 동작 테스트
# 사용법 (파이에서): bash ~/pi/setup_pi.sh
set -e
step() { echo; echo "========== $1 =========="; }

step "1/5 전원 상태"
vcgencmd get_throttled || true
echo "(throttled=0x0 이면 정상, 아니면 전압 부족)"

step "2/5 기본 패키지 (sudo 비밀번호를 물어보면 파이 비밀번호 입력)"
sudo apt-get update
sudo apt-get install -y python3-venv curl
sudo usermod -aG dialout "$USER"

step "3/5 Ollama + 감정 분류 모델 (약 1GB, 시간이 좀 걸려요)"
if ! command -v ollama >/dev/null; then
  curl -fsSL https://ollama.com/install.sh | sh
fi
for i in $(seq 1 20); do curl -s localhost:11434 >/dev/null && break; sleep 1; done
ollama pull qwen2.5:1.5b

step "4/5 파이썬 가상환경"
[ -d ~/buddy-venv ] || python3 -m venv ~/buddy-venv
~/buddy-venv/bin/pip install -q --upgrade pip
~/buddy-venv/bin/pip install -q pyserial requests

step "5/5 감정 분류 테스트"
cd ~/pi
~/buddy-venv/bin/python - <<'PY'
import buddy_pi
for s in ["오늘 시험 잘 봐서 너무 신나", "요즘 너무 우울하고 힘들어", "진짜 짜증나 죽겠네"]:
    probs, latency = buddy_pi.classify(s, buddy_pi.DEFAULT_MODEL)
    print(f"{s}  ->  " + "  ".join(f"{k}={p:.2f}" for k, p in zip(buddy_pi.LABELS, probs)) + f"  ({latency:.1f}s)")
PY

echo
echo "세팅 끝! 아두이노를 파이에 꽂고, 채팅 서버 자동 실행을 등록하세요:"
echo "  bash ~/pi/install_service.sh"
