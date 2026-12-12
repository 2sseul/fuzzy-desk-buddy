"""
퍼지 데스크 버디 — 라즈베리파이 쪽
  맥 채팅 앱(또는 키보드)으로 받은 문장 → SLM(Ollama, 파이 CPU)이 감정 확률 분류
  → 아두이노로 "E,기쁨,슬픔,화남,중립" 전송 → 아두이노가 퍼지 소속도로 사용

실행:
  python buddy_pi.py           # 채팅 서버 (맥 Buddy Chat 앱이 접속, 기본 포트 8765)
  python buddy_pi.py --text    # 키보드로 문장 입력해서 테스트
  python buddy_pi.py --no-arduino --text   # 아두이노 없이 분류만 테스트

로그 (논문 실험용): logs/emotion_log.csv, logs/sensor_log.csv
"""

import argparse
import random
import re
import csv
import glob
import json
import os
import sys
import threading
import time
from datetime import datetime

import requests

LABELS = ["happy", "sad", "angry", "neutral"]
OLLAMA_URL = "http://localhost:11434/api/generate"
DEFAULT_MODEL = "qwen2.5:1.5b"

PROMPT = """너는 한국어 말투에서 감정을 읽는 분류기야.
문장을 말한 사람의 감정을 happy(기쁨), sad(슬픔), angry(화남), neutral(중립) 확률로 나눠.
짧은 말이나 감탄사도 말투로 판단해. 확실히 감정이 없을 때만 neutral을 높게 줘.
네 값의 합은 1, 다른 말 없이 JSON만 출력해.

문장: "반가워" -> {{"happy": 0.8, "sad": 0.0, "angry": 0.0, "neutral": 0.2}}
문장: "오늘 시험 망했어" -> {{"happy": 0.0, "sad": 0.8, "angry": 0.1, "neutral": 0.1}}
문장: "아 진짜 짜증나" -> {{"happy": 0.0, "sad": 0.1, "angry": 0.85, "neutral": 0.05}}
문장: "지금 몇 시야" -> {{"happy": 0.05, "sad": 0.0, "angry": 0.0, "neutral": 0.95}}
문장: "와 대박 너무 좋아" -> {{"happy": 0.95, "sad": 0.0, "angry": 0.0, "neutral": 0.05}}
문장: "보고 싶다" -> {{"happy": 0.1, "sad": 0.75, "angry": 0.0, "neutral": 0.15}}
문장: "아악" -> {{"happy": 0.0, "sad": 0.2, "angry": 0.6, "neutral": 0.2}}

문장: "{text}" ->"""

# 평가용: 예시 없이 설명만 주는 프롬프트 (eval/eval_emotion.py 에서 비교)
ZERO_SHOT_PROMPT = """너는 한국어 말투에서 감정을 읽는 분류기야.
문장을 말한 사람의 감정을 happy(기쁨), sad(슬픔), angry(화남), neutral(중립) 확률로 나눠.
네 값의 합은 1, 다른 말 없이 JSON만 출력해. 형식: {{"happy": 0.0, "sad": 0.0, "angry": 0.0, "neutral": 0.0}}

문장: "{text}" ->"""

os.makedirs("logs", exist_ok=True)


# ---------------------------------------------------------------- SLM
def classify(text, model, prompt=None, json_mode=True):
    t0 = time.time()
    r = requests.post(
        OLLAMA_URL,
        json={
            "model": model,
            "prompt": (prompt or PROMPT).format(text=text),
            **({"format": "json"} if json_mode else {}),
            "stream": False,
            "options": {"temperature": 0, "num_predict": 60},
            "keep_alive": "30m",   # 모델을 메모리에 계속 올려둬서 첫 응답 지연을 없앰
        },
        timeout=120,
    )
    r.raise_for_status()
    latency = time.time() - t0
    try:
        resp = r.json()["response"]
        m = re.search(r"\{.*?\}", resp, re.S)   # JSON 모드가 아닐 때 앞뒤 군더더기 제거
        data = json.loads(m.group(0) if m else resp)
        probs = [max(0.0, float(data.get(k, 0))) for k in LABELS]
    except (ValueError, KeyError, TypeError):
        probs = [0, 0, 0, 1]  # 형식이 틀리면 중립으로 처리
    s = sum(probs) or 1.0
    probs = [p / s for p in probs]
    return probs, latency


# ---------------------------------------------------------------- 맥 협업 추론 + 자동 대체
class Accelerator:
    """같은 와이파이의 맥(파인튜닝한 0.5B, MLX 서버)에 감정 판정을 맡기고,
    맥이 꺼져 있거나 응답이 늦으면 파이가 직접 판정 (대화는 집 밖으로 나가지 않음).
    맥 서버: finetune/serve_mac.sh  (mlx_lm.server, OpenAI 호환 API)"""

    def __init__(self, url, check_every=10, timeout=4.0, watch=True):
        self.url = url.rstrip("/") if url else ""
        self.timeout = timeout
        self.alive = False
        self.last_check = 0.0
        self.check_every = check_every
        self.lock = threading.Lock()
        if self.url and watch:
            threading.Thread(target=self._watch, daemon=True).start()

    def _ping(self):
        try:
            requests.get(self.url + "/v1/models", timeout=1.0).raise_for_status()
            return True
        except requests.RequestException:
            return False

    def _watch(self):
        while True:
            ok = self._ping()
            if ok != self.alive:
                print(f"  [협업] 맥 {'연결됨' if ok else '끊김 → 파이 단독 판정'}")
            self.alive = ok
            time.sleep(self.check_every)

    def classify(self, text):
        t0 = time.time()
        r = requests.post(self.url + "/v1/chat/completions", timeout=self.timeout, json={
            "messages": [{"role": "user", "content": ZERO_SHOT_PROMPT.format(text=text)}],
            "temperature": 0, "max_tokens": 60})
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        m = re.search(r"\{.*?\}", content, re.S)
        data = json.loads(m.group(0))
        probs = [max(0.0, float(data.get(k, 0))) for k in LABELS]
        s = sum(probs) or 1.0
        return [p / s for p in probs], time.time() - t0


ACCEL = Accelerator(os.environ.get("BUDDY_ACCEL", "http://iseului-MacBookPro.local:8080"))


def classify_auto(text, model, accel=None):
    """맥이 살아 있으면 맥에서, 실패하면 바로 파이에서. (probs, latency, 판정 장소) 반환"""
    accel = accel or ACCEL
    t0 = time.time()
    if accel.url and accel.alive:
        try:
            probs, lat = accel.classify(text)
            return probs, lat, "mac"
        except (requests.RequestException, ValueError, KeyError, AttributeError):
            accel.alive = False          # 다음 확인 때까지 파이로 판정
            print("  [협업] 맥 응답 실패 → 파이로 대체")
    probs, _ = classify(text, model)
    return probs, time.time() - t0, "pi"


# ---------------------------------------------------------------- 아두이노
class Arduino:
    STATUS_KEYS = ["light", "dist_cm", "temp_c", "interest", "mood", "energy", "hunger", "level",
                   "humid", "discomfort", "sound"]
    # 아두이노 sendFuzzy() 순서와 같아야 함
    FUZZY_KEYS = ["near", "mid", "far", "dark", "bright", "int_low", "int_high", "comfy", "muggy",
                  "full", "hungry", "night", "lonely", "u_happy", "u_sad", "u_angry", "u_neutral",
                  "certainty", "sit_min", "break_urge"]

    def __init__(self, enabled=True):
        self.ser = None
        self.status = {}          # 마지막 S 줄
        self.fuzzy = {}           # 마지막 F 줄 (퍼지 소속도)
        self.on_event = None      # V 이벤트가 오면 호출 (돌봄 기록용)
        self.events = []          # 최근 V 이벤트 [(id, key)]
        self.next_id = 1
        self.lock = threading.Lock()
        if not enabled:
            return
        import serial
        # 라즈베리파이(리눅스)와 맥 둘 다 지원
        ports = (glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*")
                 + glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/cu.usbserial*"))
        if not ports:
            print("[!] 아두이노를 못 찾았어요. USB 연결을 확인하세요.")
            sys.exit(1)
        self.ser = serial.Serial(ports[0], 9600, timeout=1)
        time.sleep(2)  # 연결하면 아두이노가 재부팅됨
        print(f"[OK] 아두이노 연결: {ports[0]}")
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self.send_time_forever, daemon=True).start()

    def send(self, line):
        if self.ser:
            with self.lock:
                self.ser.write((line + "\n").encode())

    def _reader(self):
        """아두이노가 1초마다 보내는 S,밝기,거리,온도,관심도,기분,에너지,배고픔,레벨 을 기록.
        V,<이벤트> 줄(예: V,eat)은 캐릭터 반응 이벤트로, 나중에 음성 출력에 쓸 수 있게 화면에 표시."""
        path = "logs/sensor_log.csv"
        new = not os.path.exists(path)
        with open(path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time"] + self.STATUS_KEYS)
            while True:
                try:
                    line = self.ser.readline().decode(errors="ignore").strip()
                except Exception:
                    continue
                if line.startswith("S,"):
                    vals = line[2:].split(",")
                    w.writerow([datetime.now().isoformat(timespec="seconds")] + vals)
                    f.flush()
                    if len(vals) >= 8:
                        try:
                            with self.lock:
                                self.status = dict(zip(self.STATUS_KEYS, map(float, vals)))
                        except ValueError:
                            pass
                elif line.startswith("F,"):
                    try:
                        vals = list(map(float, line[2:].split(",")))
                        if len(vals) == len(self.FUZZY_KEYS):
                            with self.lock:
                                self.fuzzy = dict(zip(self.FUZZY_KEYS, vals))
                    except ValueError:
                        pass
                elif line.startswith("A,"):
                    print(f"  [아두이노 응답] {line[2:]}")
                elif line.startswith("V,"):
                    key = line[2:]
                    print(f"  [버디] {key}")
                    self.add_event(key)

    def add_event(self, key):
        with self.lock:
            self.events.append((self.next_id, key))
            self.next_id += 1
            self.events = self.events[-50:]
        if self.on_event:
            self.on_event(key)

    def send_time_forever(self):
        """아두이노엔 시계가 없어서 파이가 1분마다 현재 시각을 알려줌 (밤·아침 판단용)"""
        while True:
            now = datetime.now()
            self.send(f"T,{now.hour},{now.minute}")
            time.sleep(60)

    def snapshot(self, since=0):
        with self.lock:
            return {"status": dict(self.status), "fuzzy": dict(self.fuzzy), "accel": ACCEL.alive,
                    "events": [{"id": i, "key": k} for i, k in self.events if i > since],
                    "last_id": self.next_id - 1}


# ---------------------------------------------------------------- 적응형 소속함수
def calibrate_light(path="logs/sensor_log.csv", hours=72, min_samples=300):
    """사용자 방의 밝기 분포로 '어두움·보통·밝음' 소속함수 경계값을 계산.
    아두이노는 고정 경계값 대신 이 값으로 추론함 (MCU는 추론, 엣지는 학습).
    m = 중앙값(평소 밝기)일 때  어두움 lowSh(0.35m, 0.7m), 보통 tri(0.35m, m, e), 밝음 highSh(d, e)
    d = max(85% 백분위, 1.15m), e = max(97% 백분위, 1.35m)"""
    try:
        rows = list(csv.DictReader(open(path)))
    except OSError:
        return None
    cutoff = time.time() - hours * 3600
    vals = []
    for r in rows:
        try:
            if datetime.fromisoformat(r["time"]).timestamp() >= cutoff:
                vals.append(float(r["light"]))
        except (KeyError, ValueError):
            pass
    if len(vals) < min_samples:
        return None
    vals.sort()
    pct = lambda q: vals[min(len(vals) - 1, int(q * (len(vals) - 1)))]
    m = pct(0.5)
    if m < 0.05:          # 거의 늘 깜깜한 기록이면 보정하지 않음
        return None
    out = [0.35 * m, 0.7 * m, m, max(pct(0.85), 1.15 * m), max(pct(0.97), 1.35 * m)]
    out = [min(1.0, round(v, 3)) for v in out]
    if not (out[0] < out[1] < out[2] <= out[3] <= out[4]):
        return None
    return {"time": datetime.now().isoformat(timespec="seconds"), "samples": len(vals),
            "a": out[0], "b": out[1], "c": out[2], "d": out[3], "e": out[4]}


def calibration_loop(ard, every_hours=6):
    """서버가 켜지면 한 번, 이후 6시간마다 보정해서 아두이노에 전송"""
    os.makedirs("data", exist_ok=True)
    time.sleep(10)
    while True:
        cal = calibrate_light()
        if cal:
            ard.send("P,L,{a},{b},{c},{d},{e}".format(**cal))
            with open("data/calibration.json", "w") as f:
                json.dump(cal, f, ensure_ascii=False)
            print(f"  [보정] 밝기 소속함수 {cal['a']}~{cal['e']} (샘플 {cal['samples']}개)")
        time.sleep(every_hours * 3600)


# ---------------------------------------------------------------- 기억 (대화·돌봄 기록)
class Memory:
    """파이가 24시간 켜져 있으면서 대화와 돌봄 기록을 저장 (아두이노는 껐다 켜면 잊음)"""
    CARE = {"eat": "밥", "pet": "쓰다듬기", "laugh": "간지럼", "dizzy": "흔들기",
            "hello": "인사", "welcome_back": "돌아옴", "levelup": "레벨업", "evolve": "진화",
            "tuckin": "재워주기", "peekaboo": "까꿍", "break_ask": "쉬자 요청", "break_ok": "쉬기 성공"}

    def __init__(self, path="data/memory.json"):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {"chats": [], "care": {}}
        self.lock = threading.Lock()

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def add_chat(self, text, top):
        with self.lock:
            self.data["chats"].append({"t": time.time(), "text": text, "top": top})
            self.data["chats"] = self.data["chats"][-500:]
            self._save()

    def add_care(self, key):
        if key not in self.CARE:
            return
        day = datetime.now().strftime("%Y-%m-%d")
        with self.lock:
            d = self.data["care"].setdefault(day, {})
            d[key] = d.get(key, 0) + 1
            self._save()

    def previous_chat(self, min_age=600, max_age=36 * 3600):
        """10분~36시간 전의 마지막 대화 (예: 어제 한 말)"""
        now = time.time()
        for c in reversed(self.data["chats"]):
            if min_age <= now - c["t"] <= max_age:
                return c
        return None

    def report(self):
        day = datetime.now().strftime("%Y-%m-%d")
        start = datetime.now().replace(hour=0, minute=0, second=0).timestamp()
        today = [c for c in self.data["chats"] if c["t"] >= start]
        emo = {}
        for c in today:
            emo[c["top"]] = emo.get(c["top"], 0) + 1
        care = self.data["care"].get(day, {})
        return {"date": day, "chats": len(today), "emotions": emo,
                "care": {self.CARE[k]: v for k, v in care.items()}}


def compose_reply(text, top, status, fuzzy, memory):
    """사용자 감정 + 아두이노 몸 상태(퍼지) + 기억으로 버디의 답을 정함.
    같은 말을 해도 버디를 어떻게 돌봤느냐에 따라 답이 달라짐."""
    hunger = status.get("hunger", 0)
    energy = status.get("energy", 60)
    mood = status.get("mood", 60)
    why = []

    # 몸으로만 할 수 있는 돌봄은 실물 버디로 유도
    if any(k in text for k in ("밥", "먹", "배고")):
        if hunger >= 40:
            return "응 배고파! 내 몸에 있는 조이스틱을 위나 아래로 꾹 눌러서 밥 줘", ["배고픔"]
        return "아직 배불러~ 나중에 조이스틱으로 줘!", ["배부름"]
    if any(k in text for k in ("쓰다듬", "만져", "토닥")):
        return "조이스틱을 좌우로 살살 흔들어서 쓰다듬어줘!", ["돌봄은 몸으로"]
    if any(k in text for k in ("잘 자", "잘자", "자자", "졸려", "재워")):
        if energy < 35:
            return "응… 졸려. 내 조도 센서를 손으로 살짝 덮어서 재워줘", ["졸림"]
        return "아직 안 졸려! 더 놀자~", ["활력 충분"]
    if "간지" in text:
        return "내 버튼 눌러봐… 히히 근데 너무 많이는 안 돼!", ["돌봄은 몸으로"]

    base = {
        "happy": random.choice(["나도 신나! ♪", "좋은 일 있었구나! 나도 기뻐"]),
        "sad": random.choice(["괜찮아… 내가 옆에 있을게", "토닥토닥… 많이 힘들었지"]),
        "angry": random.choice(["히익… 화났어? 진정해, 내가 있잖아", "무슨 일이야… 나한테 다 말해"]),
        "neutral": random.choice(["응응, 듣고 있어!", "그렇구나~ 더 얘기해줘"]),
    }[top]

    if energy < 25:
        why.append("졸림")
        base = "음냐… 졸려서 잘 못 들었어… zzZ"
    elif hunger >= 70:
        why.append("배고픔")
        base = base.rstrip("!♪ ") + "… 근데 나 배고파서 기운이 없어. 밥부터 줘!"
    elif top == "happy" and mood < 40:
        why.append("기분 낮음")
        base = "좋겠다… 나는 좀 심심했는데, 나랑도 놀아줘"

    if fuzzy.get("lonely", 0) > 0.5:
        why.append("외로움")
        base = "드디어 말 걸어줬다! " + base

    prev = memory.previous_chat() if memory else None
    if prev and energy >= 25:
        if prev["top"] == "sad" and top == "happy":
            why.append("기억")
            base = "아까는 속상하다더니 지금은 기분 좋아 보여서 다행이야!"
        elif prev["top"] == "sad" and top == "sad":
            why.append("기억")
            base = "요즘 계속 힘들구나… 오늘도 내가 옆에 있을게"

    if fuzzy.get("break_urge", 0) >= 0.6 and energy >= 25:      # 일어나기 게임과 연결
        why.append(f"앉은 지 {fuzzy.get('sit_min', 0):.0f}분")
        base += " 근데 우리 너무 오래 앉아 있었어. 1분만 일어났다 오자!"

    if fuzzy.get("night", 0) > 0.8 and energy >= 25:
        why.append("밤")
        base += " 근데 늦었어, 얼른 자!"
    return base, why


def log_emotion(text, probs, latency, model, backend="pi"):
    path = "logs/emotion_log_v2.csv"   # 판정 장소(backend) 열이 추가된 기록
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "backend", "model", "text"] + LABELS + ["latency_s"])
        used = "buddy-emo(mac)" if backend == "mac" else model
        w.writerow([datetime.now().isoformat(timespec="seconds"), backend, used, text]
                   + [f"{p:.3f}" for p in probs] + [f"{latency:.2f}"])


def handle_text(text, ard, model):
    probs, latency, backend = classify_auto(text, model)
    msg = "E," + ",".join(f"{p:.2f}" for p in probs)
    ard.send(msg)
    log_emotion(text, probs, latency, model, backend)
    pretty = "  ".join(f"{k}={p:.2f}" for k, p in zip(LABELS, probs))
    print(f'  "{text}"  →  {pretty}  ({latency:.1f}s, {backend})')
    return probs, latency, backend


# ---------------------------------------------------------------- 실행 모드
def run_text(ard, model):
    print("문장을 입력하세요 (종료: Ctrl+C)")
    while True:
        text = input("> ").strip()
        if text:
            ard.send("L1")
            handle_text(text, ard, model)


def run_server(ard, model, port):
    """맥 채팅 앱(buddy_chat.py)이 붙는 작은 HTTP 서버.
    POST /chat {"text": "..."}  → 감정 분류 후 아두이노로 전송, 결과 반환
    GET  /state?since=N         → 아두이노 상태(S)와 N번 이후 이벤트(V)
    POST /sound {"mode": 0|1|2} → 소리 켬 / 알림만 / 무음"""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    busy = threading.Lock()   # 감정 분류는 한 번에 하나씩
    memory = Memory()
    ard.on_event = memory.add_care
    if ard.ser:
        threading.Thread(target=calibration_loop, args=(ard,), daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        def _json(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path in ("/", "/index.html"):        # 다마고치 웹 화면 (브라우저·모니터·폰)
                path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "index.html")
                try:
                    with open(path, "rb") as f:
                        body = f.read()
                except OSError:
                    return self._json(404, {"error": "web/index.html 없음"})
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if u.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if u.path == "/calibration":
                try:
                    with open("data/calibration.json") as f:
                        return self._json(200, json.load(f))
                except (OSError, ValueError):
                    return self._json(200, {})
            if u.path == "/report":
                return self._json(200, memory.report())
            if u.path == "/state":
                since = int(parse_qs(u.query).get("since", ["0"])[0] or 0)
                self._json(200, ard.snapshot(since))
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            if urlparse(self.path).path == "/sound":          # 소리 모드: 0 켬, 1 알림만, 2 무음
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    mode = int(json.loads(self.rfile.read(n) or b"{}").get("mode"))
                except (ValueError, TypeError, json.JSONDecodeError):
                    return self._json(400, {"error": "bad request"})
                if mode not in (0, 1, 2):
                    return self._json(400, {"error": "mode는 0, 1, 2"})
                ard.send(f"M,{mode}")
                return self._json(200, {"sound": mode})
            if urlparse(self.path).path != "/chat":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                text = json.loads(self.rfile.read(n) or b"{}").get("text", "").strip()[:200]
            except (ValueError, json.JSONDecodeError):
                return self._json(400, {"error": "bad request"})
            if not text:
                return self._json(400, {"error": "empty"})
            with busy:
                ard.send("L1")
                try:
                    probs, latency, backend = handle_text(text, ard, model)
                except Exception as e:  # Ollama가 꺼져 있을 때 등
                    ard.send("L0")
                    return self._json(500, {"error": str(e)})
            top = LABELS[max(range(4), key=lambda i: probs[i])]
            snap = ard.snapshot(10 ** 9)
            reply, why = compose_reply(text, top, snap["status"], snap["fuzzy"], memory)
            memory.add_chat(text, top)
            self._json(200, {"probs": dict(zip(LABELS, probs)), "latency": latency, "backend": backend,
                             "reply": reply, "why": why})

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"[OK] 채팅 서버 대기 중: http://<파이 주소>:{port}  (브라우저로 열면 다마고치 화면, 종료: Ctrl+C)")
    srv.serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", action="store_true", help="키보드 입력 모드")
    ap.add_argument("--no-arduino", action="store_true", help="아두이노 없이 실행")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="Ollama 모델 이름")
    ap.add_argument("--server", action="store_true", help="맥 채팅 앱용 서버 모드 (기본값)")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    ard = Arduino(enabled=not args.no_arduino)
    try:
        if args.text:
            run_text(ard, args.model)
        else:
            run_server(ard, args.model, args.port)
    except KeyboardInterrupt:
        print("\n종료")
