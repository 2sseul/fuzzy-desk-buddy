"""
퍼지 데스크 버디 v2 — 라즈베리파이 쪽
  ReSpeaker 마이크 → Vosk(한국어 음성인식) → SLM(Ollama)이 감정 확률 분류
  → 아두이노로 "E,기쁨,슬픔,화남,중립" 전송 → 아두이노가 퍼지 소속도로 사용

실행:
  python buddy_pi.py           # 마이크로 말 걸기
  python buddy_pi.py --text    # 마이크 없이 키보드로 문장 입력해서 테스트
  python buddy_pi.py --no-arduino --text   # 아두이노 없이 분류만 테스트

로그 (논문 실험용): logs/emotion_log.csv, logs/sensor_log.csv
"""

import argparse
import csv
import glob
import json
import os
import queue
import sys
import threading
import time
from datetime import datetime

import requests

LABELS = ["happy", "sad", "angry", "neutral"]
OLLAMA_URL = "http://localhost:11434/api/generate"
DEFAULT_MODEL = "qwen2.5:1.5b"
VOSK_MODEL_DIR = os.path.expanduser("~/models/vosk-model-small-ko-0.22")

PROMPT = """너는 감정 분류기야. 아래 한국어 문장을 말한 사람의 감정을
happy(기쁨), sad(슬픔), angry(화남), neutral(중립) 네 가지 확률로 나눠.
네 값의 합은 1이 되어야 하고, 다른 말 없이 JSON만 출력해.
예시: {{"happy": 0.7, "sad": 0.1, "angry": 0.05, "neutral": 0.15}}

문장: "{text}"
"""

os.makedirs("logs", exist_ok=True)


# ---------------------------------------------------------------- SLM
def classify(text, model):
    t0 = time.time()
    r = requests.post(
        OLLAMA_URL,
        json={
            "model": model,
            "prompt": PROMPT.format(text=text),
            "format": "json",
            "stream": False,
            "options": {"temperature": 0},
        },
        timeout=120,
    )
    r.raise_for_status()
    latency = time.time() - t0
    try:
        data = json.loads(r.json()["response"])
        probs = [max(0.0, float(data.get(k, 0))) for k in LABELS]
    except (ValueError, KeyError, TypeError):
        probs = [0, 0, 0, 1]  # 형식이 틀리면 중립으로 처리
    s = sum(probs) or 1.0
    probs = [p / s for p in probs]
    return probs, latency


# ---------------------------------------------------------------- 아두이노
class Arduino:
    def __init__(self, enabled=True):
        self.ser = None
        if not enabled:
            return
        import serial
        ports = glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*")
        if not ports:
            print("[!] 아두이노를 못 찾았어요. USB 연결을 확인하세요.")
            sys.exit(1)
        self.ser = serial.Serial(ports[0], 9600, timeout=1)
        time.sleep(2)  # 연결하면 아두이노가 재부팅됨
        print(f"[OK] 아두이노 연결: {ports[0]}")
        threading.Thread(target=self._reader, daemon=True).start()

    def send(self, line):
        if self.ser:
            self.ser.write((line + "\n").encode())

    def _reader(self):
        """아두이노가 1초마다 보내는 S,밝기,거리,온도,관심도,기분,에너지,배고픔,레벨 을 기록.
        V,<이벤트> 줄(예: V,eat)은 캐릭터 반응 이벤트로, 나중에 음성 출력에 쓸 수 있게 화면에 표시."""
        path = "logs/sensor_log.csv"
        new = not os.path.exists(path)
        with open(path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "light", "dist_cm", "temp_c", "interest", "mood", "energy", "hunger", "level"])
            while True:
                try:
                    line = self.ser.readline().decode(errors="ignore").strip()
                except Exception:
                    continue
                if line.startswith("S,"):
                    w.writerow([datetime.now().isoformat(timespec="seconds")] + line[2:].split(","))
                    f.flush()
                elif line.startswith("V,"):
                    print(f"  [버디] {line[2:]}")


def log_emotion(text, probs, latency, model):
    path = "logs/emotion_log.csv"
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "model", "text"] + LABELS + ["latency_s"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), model, text]
                   + [f"{p:.3f}" for p in probs] + [f"{latency:.2f}"])


def handle_text(text, ard, model):
    probs, latency = classify(text, model)
    msg = "E," + ",".join(f"{p:.2f}" for p in probs)
    ard.send(msg)
    log_emotion(text, probs, latency, model)
    pretty = "  ".join(f"{k}={p:.2f}" for k, p in zip(LABELS, probs))
    print(f'  "{text}"  →  {pretty}  ({latency:.1f}s)')


# ---------------------------------------------------------------- 실행 모드
def run_text(ard, model):
    print("문장을 입력하세요 (종료: Ctrl+C)")
    while True:
        text = input("> ").strip()
        if text:
            ard.send("L1")
            handle_text(text, ard, model)


def find_respeaker():
    import sounddevice as sd
    for i, dev in enumerate(sd.query_devices()):
        if "respeaker" in dev["name"].lower() and dev["max_input_channels"] > 0:
            return i
    return None  # 못 찾으면 기본 마이크


def run_voice(ard, model):
    import sounddevice as sd
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    if not os.path.isdir(VOSK_MODEL_DIR):
        print(f"[!] Vosk 모델이 없어요: {VOSK_MODEL_DIR}")
        sys.exit(1)
    rec = KaldiRecognizer(Model(VOSK_MODEL_DIR), 16000)
    q = queue.Queue()
    dev = find_respeaker()
    print(f"[OK] 마이크: {sd.query_devices(dev)['name'] if dev is not None else '기본 장치'}")

    def cb(indata, frames, t, status):
        q.put(bytes(indata))

    speaking = False
    with sd.RawInputStream(samplerate=16000, blocksize=8000, device=dev,
                           dtype="int16", channels=1, callback=cb):
        print("말을 걸어보세요 (종료: Ctrl+C)")
        while True:
            data = q.get()
            if rec.AcceptWaveform(data):
                text = json.loads(rec.Result()).get("text", "").strip()
                speaking = False
                if len(text) >= 2:
                    handle_text(text, ard, model)
                else:
                    ard.send("L0")
            else:
                partial = json.loads(rec.PartialResult()).get("partial", "")
                if partial and not speaking:
                    speaking = True
                    ard.send("L1")  # 노란 LED + "listening..."


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", action="store_true", help="키보드 입력 모드")
    ap.add_argument("--no-arduino", action="store_true", help="아두이노 없이 실행")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="Ollama 모델 이름")
    args = ap.parse_args()

    ard = Arduino(enabled=not args.no_arduino)
    try:
        if args.text:
            run_text(ard, args.model)
        else:
            run_voice(ard, args.model)
    except KeyboardInterrupt:
        print("\n종료")
