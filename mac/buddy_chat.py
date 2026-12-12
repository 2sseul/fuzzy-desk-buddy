"""
버디 채팅 — 다마고치처럼 생긴 데스크 버디 창 (맥 바탕화면용)

역할: 이 앱은 버디의 '자막과 키보드'예요. 스스로 판단하지 않아요.
  - 버디의 기분·배고픔·표정은 아두이노가 센서와 퍼지 추론으로 정한 값을 그대로 보여줘요.
  - 대답은 라즈베리파이가 '사용자 감정(SLM) + 아두이노 몸 상태 + 기억'으로 만들어요.
  - 밥·쓰다듬기·간지럼은 실물 버디(조이스틱·버튼)로만 할 수 있어요.

화면 (알 아래 버튼): [집] 버디 모습  [마음] 퍼지 소속도  [기록] 오늘의 돌봄
알을 더블클릭하면 대화창을 접고 알만 띄워두는 미니 위젯이 돼요 (항상 맨 위).
실행:  python3 buddy_chat.py [파이 주소]     (기본값 kim.local)
외부 라이브러리 없이 파이썬 기본 모듈(tkinter, urllib)만 써요.
"""
import json
import math
import random
import sys
import threading
import time
import tkinter as tk
import urllib.request

PI_HOST = sys.argv[1] if len(sys.argv) > 1 else "kim.local"
PORT = 8765
BASE_URL = f"http://{PI_HOST}:{PORT}"

# ---------------------------------------------------------------- 색·글꼴
BG = "#FFF1F6"
EGG = "#C9B8F5"          # 알 몸통 (라벤더)
EGG_DARK = "#A894E8"
EGG_DOT = "#DCD0FA"
LCD = "#CFE6C4"          # 도트 화면
LCD_EDGE = "#8FA98A"
LCD_INK = "#2F4A3A"      # 화면 속 진한 도트
LCD_MID = "#93B88E"
LCD_LIGHT = "#E6F4DE"
BTN = ["#FFD36E", "#FF9DBB", "#8EDDC0"]
ME = "#B9A3F2"
BUDDY = "#FFFFFF"
EDGE = "#F3D2E0"
INK = "#5A4652"
SUB = "#B497A6"
PINK = "#FF8FB1"
WHITE = "#FFFFFF"
KO = "Apple SD Gothic Neo"
FONT = (KO, 13)
FONT_S = (KO, 10)
FONT_XS = (KO, 9)
FONT_B = (KO, 12, "bold")

W = 380
EGG_H = 430
SX0, SY0, SX1, SY1 = 70, 92, W - 70, 300     # 도트 화면 위치

# ---------------------------------------------------------------- 버디 도트 (아두이노와 같은 디자인)
STAGES = {
    "baby": ["......##.......", ".......#.......", "....#######....", "..##.......##..",
             ".#...........#.", "#.............#", "#.............#", "#.............#",
             "#.............#", "#.............#", "#.............#", ".#...........#.",
             "..##.......##..", "....#######....", "...##.....##...", "..............."],
    "kid": ["...............", "...............", ".##.........##.", "#..#########..#",
            "#.............#", "#.............#", "#.............#", "#.............#",
            "#.............#", "#.............#", "#.............#", ".#...........#.",
            "..##.......##..", "....#######....", "...##.....##...", "..............."],
    "adult": [".#...........#.", ".##.........##.", ".#.#.......#.#.", "#...#######...#",
              "#.............#", "#.............#", "#.............#", "#.............#",
              "#.............#", "#.............#", "#.............#", ".#...........#.",
              "..###########..", "......###......", "...##.....##...", "..............."],
    "king": [".#...#.#.#...#.", ".##..#####..##.", ".#.#.......#.#.", "#...#######...#",
             "#.............#", "#.............#", "#.............#", "#.............#",
             "#.............#", "#.............#", "#.............#", ".#...........#.",
             "..###########..", "......###......", "...##.....##...", "..............."],
}
EYES = {
    "open":  ["...", ".##", ".##", ".##", "..."],
    "blink": ["...", "...", "...", ".##", "..."],
    "happy": ["...", ".#.", "#.#", "...", "..."],
    "sleep": ["...", "...", "#.#", ".#.", "..."],
    "sad":   ["..#", ".#.", "...", ".##", ".##"],
    "wow":   ["###", "#.#", "#.#", "###", "..."],
    "love":  ["...", "#.#", "###", ".#.", "..."],
    "dizzy": ["...", "#.#", ".#.", "#.#", "..."],
    "angry": ["#..", ".#.", "...", ".##", ".##"],
}
MOUTH = {
    "cat":   [".....", "#.#.#", ".#.#."],
    "smile": ["#...#", ".###.", "....."],
    "grin":  ["#####", ".###.", "....."],
    "frown": [".....", ".###.", "#...#"],
    "o":     [".###.", ".#.#.", ".###."],
    "wavy":  [".....", ".#.#.", "#.#.#"],
    "nom":   [".###.", "#...#", ".###."],
    "flat":  [".....", ".###.", "....."],
}
# 화면 위쪽 상태 아이콘 (5x5 도트)
ICONS = {
    "heart": [".#.#.", "#####", "#####", ".###.", "..#.."],
    "rice":  ["..#..", ".#o#.", "#ooo#", "#nnn#", "#####"],
    "moon":  [".##..", "##...", "##...", "##...", ".##.."],
    "drop":  ["..#..", ".###.", "#####", "#####", ".###."],
}
STAGE_KO = {"baby": "아기", "kid": "어린이", "adult": "어른", "king": "왕"}


def stage_of(level):
    return "king" if level >= 9 else "adult" if level >= 6 else "kid" if level >= 3 else "baby"


def compose(stage, eye, mouth, blush):
    g = [list(r) for r in STAGES[stage]]
    for r in range(3, 14):                      # 몸 안쪽은 밝게 채움
        idx = [i for i, ch in enumerate(g[r]) if ch == "#"]
        if len(idx) >= 2:
            for i in range(idx[0] + 1, idx[-1]):
                if g[r][i] == ".":
                    g[r][i] = "o"
    for r in range(5):
        for c in range(3):
            if EYES[eye][r][c] == "#":
                g[3 + r][2 + c] = "#"
                g[3 + r][12 - c] = "#"
    for r in range(3):
        for c in range(5):
            if MOUTH[mouth][r][c] == "#":
                g[9 + r][5 + c] = "#"
    if blush:
        for c in (2, 3, 11, 12):
            g[8][c] = "*"
    return g


# ---------------------------------------------------------------- 아두이노 이벤트 → 말·표정
LINES = {
    "hello":        ["안녕! 왔구나 ☺", "오! 반가워!"],
    "welcome_back": ["돌아왔다!! 보고 싶었어", "어디 갔었어~ 기다렸잖아!"],
    "lonely":       ["어디 갔어…? 심심해", "혼자 있으니까 외로워…"],
    "morning":      ["좋은 아침! 잘 잤어? ☀", "일어났다! 오늘도 잘 부탁해"],
    "pet":          ["골골골~ 기분 좋아 ♥", "더 쓰다듬어줘~"],
    "laugh":        ["꺄하하! 간지러워!", "히히히 그만~"],
    "stop":         ["그만해애! 이제 진짜 싫어!", "간지럼은 이제 그만!"],
    "dizzy":        ["어지러워~ @_@", "세상이 빙글빙글…"],
    "eat":          ["냠냠! 맛있다 ♪", "밥 최고야!"],
    "full":         ["배불러… 더는 못 먹어", "나 이미 배불러!"],
    "hungry":       ["배고파… 조이스틱으로 밥 줘", "꼬르륵… 밥 언제 줘?"],
    "levelup":      ["레벨업! 나 좀 컸지? ✨"],
    "evolve":       ["진화했다!! 나 달라졌지? ✨"],
    "sleep":        ["졸려… zzZ"],
    "sleepy":       ["졸려… 조도 센서를 손으로 덮어서 재워줘", "하암… 이불 덮어줘 (조도 센서를 가려줘)"],
    "tuckin":       ["이불 덮어줘서 고마워… 잘 자 ♥", "포근하다… 굿나잇"],
    "dark":         ["앗 깜깜해! 아직 안 졸린데?", "누가 불 껐어?!"],
    "peekaboo":     ["까꿍! 히히", "어디 갔나 했잖아~ 까꿍!"],
}
# (눈, 입, 볼터치, 효과)
EVENT_FACE = {
    "hello": ("wow", "o", False, "hop"), "welcome_back": ("happy", "grin", True, "heart"),
    "lonely": ("sad", "flat", False, None), "morning": ("happy", "smile", True, "star"),
    "pet": ("love", "smile", True, "heart"), "laugh": ("happy", "grin", True, "hop"),
    "stop": ("angry", "frown", False, None), "dizzy": ("dizzy", "wavy", False, "shake"),
    "eat": ("happy", "nom", True, "note"), "full": ("sad", "cat", False, None),
    "hungry": ("sad", "wavy", False, None), "levelup": ("wow", "grin", True, "star"),
    "evolve": ("wow", "grin", True, "star"), "sleep": ("sleep", "o", False, None),
    "sleepy": ("sleep", "o", False, None), "tuckin": ("sleep", "smile", True, "heart"),
    "dark": ("wow", "o", False, "shake"), "peekaboo": ("happy", "grin", True, "hop"),
    "user_happy": ("happy", "grin", True, "note"), "user_sad": ("sad", "frown", False, None),
    "user_angry": ("wow", "o", False, "shake"), "user_neutral": ("open", "cat", False, None),
}
LABEL_KO = {"happy": "기쁨", "sad": "슬픔", "angry": "화남", "neutral": "중립"}

# '마음' 화면에 보여줄 퍼지 소속도 (아두이노 F 줄)
MIND_ROWS = [
    ("거리", [("가까움", "near"), ("멂", "far")]),
    ("밝기", [("어두움", "dark"), ("밝음", "bright")]),
    ("관심", [("낮음", "int_low"), ("높음", "int_high")]),
    ("불쾌", [("쾌적", "comfy"), ("끈적", "muggy")]),
    ("배", [("부름", "full"), ("고픔", "hungry")]),
    ("마음", [("밤", "night"), ("외로움", "lonely")]),
    ("너", [("기쁨", "u_happy"), ("슬픔", "u_sad")]),
    ("판단", [("확신도", "certainty"), ("화남", "u_angry")]),
]


def http_json(path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE_URL + path, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def round_rect(c, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


def draw_pixels(c, rows, x, y, s, colors, tag=None):
    for r, row in enumerate(rows):
        for col, ch in enumerate(row):
            fill = colors.get(ch)
            if fill:
                c.create_rectangle(x + col * s, y + r * s, x + col * s + s - 1, y + r * s + s - 1,
                                   fill=fill, outline="", tags=tag)


def egg_points(cx, top, bottom, half_w):
    """위는 좁고 아래는 넓은 알 모양"""
    pts = []
    h = bottom - top
    for i in range(0, 361, 6):
        a = math.radians(i)
        y = math.cos(a)                      # 1(위) ~ -1(아래)
        x = math.sin(a)
        width = half_w * (0.86 + 0.14 * -y)  # 아래쪽이 조금 더 넓음
        pts += [cx + x * width, top + h / 2 - y * h / 2]
    return pts


# ---------------------------------------------------------------- 앱
class BuddyChat:
    def __init__(self, root):
        self.root = root
        root.title("버디")
        root.geometry(f"{W}x760-24+40")          # 화면 오른쪽 위에 띄움
        root.resizable(False, True)
        root.minsize(W, 600)
        root.configure(bg=BG)
        root.attributes("-topmost", True)

        self.status, self.fuzzy, self.report = {}, {}, None
        self.last_id = None
        self.mode = "home"
        self.face, self.face_until = None, 0
        self.effect, self.effect_until = None, 0
        self.speech, self.speech_until = None, 0
        self.blink_until = 0
        self.connected = None
        self.particles = []
        self.walk_x, self.walk_dir = 0.0, 1
        self.t0 = time.time()
        self.y = 10
        self.waiting = False
        self.pending = []
        self.pressed = None

        self.egg = tk.Canvas(root, width=W, height=EGG_H, bg=BG, highlightthickness=0)
        self.egg.pack()
        self.egg.bind("<Button-1>", self.on_egg_click)
        self.egg.bind("<ButtonRelease-1>", lambda e: setattr(self, "pressed", None))
        self.egg.bind("<Double-Button-1>", self.toggle_mini)     # 알을 더블클릭하면 미니 모드
        self.mini = False

        self.chat = tk.Canvas(root, bg=BG, highlightthickness=0)
        self.chat.pack(fill="both", expand=True)
        self.chat.bind("<MouseWheel>", lambda e: self.chat.yview_scroll(int(-e.delta), "units"))

        self.bar = tk.Canvas(root, width=W, height=62, bg=BG, highlightthickness=0)
        self.bar.pack(fill="x")
        round_rect(self.bar, 14, 8, W - 70, 52, 22, fill=WHITE, outline=EDGE, width=2)
        self.entry = tk.Entry(self.bar, font=FONT, relief="flat", bd=0, bg=WHITE, fg=SUB,
                              insertbackground=PINK, highlightthickness=0)
        self.bar.create_window(32, 30, window=self.entry, anchor="w", width=W - 120, height=30)
        self.entry.insert(0, "버디에게 말 걸기…")
        self.entry.bind("<FocusIn>", self.clear_placeholder)
        self.entry.bind("<Key>", self.clear_placeholder, add="+")
        self.entry.bind("<Return>", lambda e: self.send())
        self.send_btn = self.bar.create_oval(W - 60, 8, W - 16, 52, fill=PINK, outline="")
        self.send_icon = self.bar.create_text(W - 38, 30, text="♥", font=(KO, 18, "bold"), fill=WHITE)
        for item in (self.send_btn, self.send_icon):
            self.bar.tag_bind(item, "<Button-1>", lambda e: self.send())

        self.say_buddy("안녕! 나한테 하고 싶은 말을 적어줘 ☺")
        self.poll()
        self.animate()

    def clear_placeholder(self, _=None):
        if self.entry.cget("fg") == SUB:
            self.entry.delete(0, "end")
            self.entry.configure(fg=INK)

    # ================================================================ 알 (기기)
    def buttons(self):
        y = SY1 + 62
        return [(W / 2 - 92, y + 8, "home", "집"), (W / 2, y + 22, "mind", "마음"), (W / 2 + 92, y + 8, "log", "기록")]

    def on_egg_click(self, e):
        if SX0 - 8 <= e.x <= SX0 + 58 and SY0 - 32 <= e.y <= SY0 - 11:
            return self.cycle_sound()
        for i, (bx, by, mode, _) in enumerate(self.buttons()):
            if (e.x - bx) ** 2 + (e.y - by) ** 2 <= 22 ** 2:
                self.pressed = mode
                self.mode = mode
                if mode == "log":
                    self.fetch_report()
                return
        # 집 화면의 상태 아이콘을 누르면: 돌봄은 실물 버디로
        if self.mode == "home" and SY0 + 8 <= e.y <= SY0 + 30:
            if e.x < W / 2:
                self.hint("쓰다듬기는 내 몸의 조이스틱을 좌우로 흔들어줘!")
            else:
                self.hint("밥은 조이스틱을 위나 아래로 꾹! 진짜 내 몸으로 줘야 먹을 수 있어")

    def toggle_mini(self, e=None):
        """대화창을 접고 알만 작게 띄워두는 위젯 모드 ↔ 대화 모드"""
        for (bx, by, _m, _l) in self.buttons():
            if e is not None and (e.x - bx) ** 2 + (e.y - by) ** 2 <= 22 ** 2:
                return
        if e is not None and SX0 - 8 <= e.x <= SX0 + 58 and SY0 - 32 <= e.y <= SY0 - 11:
            return                       # 소리 버튼 연타는 미니 모드로 안 바꿈
        self.mini = not self.mini
        if self.mini:
            self.chat.pack_forget()
            self.bar.pack_forget()
            self.root.minsize(W, EGG_H)
            self.root.geometry(f"{W}x{EGG_H}")
        else:
            self.chat.pack(fill="both", expand=True)
            self.bar.pack(fill="x")
            self.root.minsize(W, 600)
            self.root.geometry(f"{W}x760")
            self.entry.focus_set()

    def hint(self, text):
        self.speech, self.speech_until = text, time.time() + 3.5

    def draw_egg(self, c, t):
        # 키링 고리
        c.create_oval(W / 2 - 16, 6, W / 2 + 16, 34, outline=EGG_DARK, width=5)
        c.create_polygon(egg_points(W / 2 + 3, 24, EGG_H - 4, 166), smooth=True, fill=EGG_DARK, outline="")
        c.create_polygon(egg_points(W / 2, 20, EGG_H - 10, 164), smooth=True, fill=EGG, outline="")
        # 땡땡이 무늬
        for (dx, dy) in [(52, 120), (W - 58, 140), (44, 300), (W - 46, 290), (90, 380), (W - 96, 386),
                         (W / 2, 58)]:
            c.create_oval(dx - 7, dy - 7, dx + 7, dy + 7, fill=EGG_DOT, outline="")
        c.create_text(W / 2, 72, text="♥ BUDDY ♥", font=(KO, 11, "bold"), fill=WHITE)

        # 화면 테두리
        round_rect(c, SX0 - 12, SY0 - 12, SX1 + 12, SY1 + 12, 26, fill=WHITE, outline="")
        round_rect(c, SX0, SY0, SX1, SY1, 16, fill=LCD, outline=LCD_EDGE, width=2)
        # 화면 도트 격자 느낌
        for gx in range(SX0 + 8, SX1 - 4, 8):
            c.create_line(gx, SY0 + 4, gx, SY1 - 4, fill="#C6DEBB")
        # 버튼 3개
        for i, (bx, by, mode, label) in enumerate(self.buttons()):
            down = 2 if (self.pressed == mode) else 0
            c.create_oval(bx - 20, by - 18, bx + 20, by + 22, fill=EGG_DARK, outline="")
            c.create_oval(bx - 20, by - 20 + down, bx + 20, by + 20 + down, fill=BTN[i], outline=WHITE, width=3)
            sel = self.mode == mode
            c.create_text(bx, by + 34, text=label, font=(KO, 10, "bold"), fill=WHITE if sel else "#6B55C9")
        # 소리 모드 (누르면 켬 → 알림만 → 무음)
        round_rect(c, SX0 - 6, SY0 - 30, SX0 + 56, SY0 - 13, 8, fill=WHITE, outline="")
        c.create_text(SX0 + 25, SY0 - 21, text=self.sound_label(), font=(KO, 9, "bold"), fill="#6B55C9")

    SOUND_LABELS = ["♪ 소리", "! 알림만", "× 무음"]

    def sound_label(self):
        m = int(self.status.get("sound", 0) or 0)
        return self.SOUND_LABELS[m] if 0 <= m < 3 else self.SOUND_LABELS[0]

    def cycle_sound(self):
        nxt = (int(self.status.get("sound", 0) or 0) + 1) % 3
        self.status["sound"] = nxt
        self.hint(["소리 켰어!", "중요한 알림만 소리 낼게", "쉿, 조용히 있을게"][nxt])

        def work():
            try:
                http_json("/sound", {"mode": nxt})
            except Exception:
                pass          # 다음 폴링에서 실제 상태로 맞춰짐
        threading.Thread(target=work, daemon=True).start()

    # ================================================================ 화면: 집
    def current_face(self):
        now = time.time()
        if self.face and now < self.face_until:
            return self.face[:3]
        mood = self.status.get("mood", 60)
        hunger = self.status.get("hunger", 0)
        energy = self.status.get("energy", 60)
        if energy < 25:
            return ("sleep", "o", False)
        if hunger >= 70:
            return ("sad", "wavy", False)
        if self.fuzzy.get("lonely", 0) > 0.7:
            return ("sad", "flat", False)
        if mood >= 70:
            return ("open", "smile", True)
        if mood >= 45:
            return ("open", "cat", False)
        return ("sad", "frown", False)

    def draw_icon_meter(self, c, x, y, icon, val):
        draw_pixels(c, ICONS[icon], x, y, 3, {"#": LCD_INK, "o": LCD_LIGHT, "n": LCD_INK})
        n = round(max(0, min(100, val)) / 25)
        for i in range(4):
            fill = LCD_INK if i < n else LCD_MID
            c.create_rectangle(x + 20 + i * 9, y + 3, x + 26 + i * 9, y + 12, fill=fill, outline="")

    def draw_home(self, c, t, now):
        level = int(self.status.get("level", 1) or 1)
        mood = self.status.get("mood", 0)
        full = 100 - self.status.get("hunger", 0)
        self.draw_icon_meter(c, SX0 + 12, SY0 + 10, "heart", mood)
        self.draw_icon_meter(c, SX1 - 70, SY0 + 10, "rice", full)

        eye, mouth, blush = self.current_face()
        sleeping = eye == "sleep"
        if eye == "open" and now < self.blink_until:
            eye = "blink"
        effect = self.effect if now < self.effect_until else None
        if not sleeping and not self.waiting:
            self.walk_x += 0.5 * self.walk_dir
            if abs(self.walk_x) > 48 or random.random() < 0.004:
                self.walk_dir *= -1
        bob = 0 if sleeping else abs(math.sin(t * 3.2)) * 4
        if effect == "hop":
            bob = abs(math.sin(t * 9)) * 14
        shake = math.sin(t * 40) * 3 if effect == "shake" else 0
        s = 5
        floor = SY1 - 26
        cx = W / 2 + self.walk_x + shake - 15 * s / 2
        cy = floor - 16 * s + 6 - bob
        c.create_line(SX0 + 14, floor + 2, SX1 - 14, floor + 2, fill=LCD_MID, width=2, dash=(4, 4))
        draw_pixels(c, compose(stage_of(level), eye, mouth, blush), cx, cy, s,
                    {"#": LCD_INK, "o": LCD_LIGHT, "*": PINK})

        if effect in ("heart", "note", "star") and random.random() < 0.35:
            ch = {"heart": "♥", "note": "♪", "star": "★"}[effect]
            self.particles.append([cx + random.uniform(0, 15 * s), cy + 8, random.uniform(1.0, 1.8), ch, 1.2])
        if sleeping and random.random() < 0.06:
            self.particles.append([cx + 15 * s, cy + 6, 0.7, "z", 1.8])
        alive = []
        for p in self.particles:
            p[1] -= p[2]
            p[4] -= 0.05
            if p[4] > 0 and p[1] > SY0 + 30:
                c.create_text(p[0], p[1], text=p[3], font=(KO, 13, "bold"),
                              fill=PINK if p[3] == "♥" else LCD_INK)
                alive.append(p)
        self.particles = alive

        if self.speech and now < self.speech_until:
            text = self.speech if len(self.speech) <= 15 else self.speech[:14] + "…"
            tx = min(max(W / 2 + self.walk_x, SX0 + 80), SX1 - 80)
            tid = c.create_text(tx, SY0 + 50, text=text, font=FONT_XS, fill=LCD_INK)
            x0, y0, x1, y1 = c.bbox(tid)
            round_rect(c, x0 - 8, y0 - 4, x1 + 8, y1 + 4, 10, fill=WHITE, outline=LCD_INK, width=2)
            c.create_polygon(tx - 5, y1 + 3, tx + 5, y1 + 3, tx, y1 + 9, fill=WHITE, outline="")
            c.tag_raise(tid)

        c.create_text(SX0 + 14, SY1 - 12, text=f"Lv{level} {STAGE_KO[stage_of(level)]}", font=(KO, 10, "bold"),
                      fill=LCD_INK, anchor="w")
        temp = self.status.get("temp_c")
        if temp is not None:
            c.create_text(SX1 - 14, SY1 - 12, text=f"{temp:.0f}℃ {self.status.get('humid', 0):.0f}%",
                          font=FONT_XS, fill=LCD_INK, anchor="e")

    # ================================================================ 화면: 마음 (퍼지)
    def draw_mind(self, c):
        c.create_text(W / 2, SY0 + 16, text="버디 마음속 · 퍼지 소속도", font=(KO, 10, "bold"), fill=LCD_INK)
        if not self.fuzzy:
            c.create_text(W / 2, (SY0 + SY1) / 2, text="아두이노 연결을\n기다리는 중…", font=FONT_S,
                          fill=LCD_INK, justify="center")
            return
        y = SY0 + 34
        for title, pair in MIND_ROWS:
            c.create_text(SX0 + 12, y + 6, text=title, font=(KO, 9, "bold"), fill=LCD_INK, anchor="w")
            for j, (label, key) in enumerate(pair):
                x = SX0 + 44 + j * 98
                v = max(0.0, min(1.0, self.fuzzy.get(key, 0)))
                c.create_text(x, y + 6, text=label, font=FONT_XS, fill=LCD_INK, anchor="w")
                bx = x + 40
                for k in range(5):
                    fill = LCD_INK if v >= (k + 0.5) / 5 else LCD_MID
                    c.create_rectangle(bx + k * 9, y + 1, bx + k * 9 + 6, y + 11, fill=fill, outline="")
            y += 18
        mood = self.status.get("mood", 0)
        energy = self.status.get("energy", 0)
        c.create_line(SX0 + 12, y + 2, SX1 - 12, y + 2, fill=LCD_MID)
        c.create_text(W / 2, y + 14, text=f"→ 기분 {mood:.0f}  활력 {energy:.0f}  쉬자 {self.fuzzy.get('break_urge', 0) * 100:.0f}%", font=(KO, 11, "bold"),
                      fill=LCD_INK)

    # ================================================================ 화면: 기록
    def fetch_report(self):
        def work():
            try:
                rep = http_json("/report", timeout=3)
            except Exception:
                rep = None
            self.root.after(0, lambda: setattr(self, "report", rep))
        threading.Thread(target=work, daemon=True).start()

    def draw_log(self, c):
        c.create_text(W / 2, SY0 + 16, text="오늘의 돌봄 기록", font=(KO, 10, "bold"), fill=LCD_INK)
        rep = self.report
        if not rep:
            c.create_text(W / 2, (SY0 + SY1) / 2, text="파이에서 기록을\n불러오는 중…", font=FONT_S,
                          fill=LCD_INK, justify="center")
            return
        care = rep.get("care", {})
        rows = [("밥", "rice"), ("쓰다듬기", "heart"), ("재워주기", None), ("간지럼", None), ("까꿍", None)]
        y = SY0 + 40
        for label, icon in rows:
            n = care.get(label, 0)
            c.create_text(SX0 + 24, y, text=label, font=FONT_S, fill=LCD_INK, anchor="w")
            c.create_text(SX1 - 24, y, text=f"{n}번", font=(KO, 10, "bold"), fill=LCD_INK, anchor="e")
            y += 20
        c.create_text(SX0 + 24, y, text="일어나기 성공", font=FONT_S, fill=LCD_INK, anchor="w")
        c.create_text(SX1 - 24, y, text=f"{care.get('쉬기 성공', 0)} / {care.get('쉬자 요청', 0)}번",
                      font=(KO, 10, "bold"), fill=LCD_INK, anchor="e")
        y += 20
        emo = rep.get("emotions", {})
        top = max(emo, key=emo.get) if emo else None
        c.create_line(SX0 + 16, y - 6, SX1 - 16, y - 6, fill=LCD_MID)
        c.create_text(SX0 + 24, y + 8, text=f"대화 {rep.get('chats', 0)}번", font=FONT_S, fill=LCD_INK, anchor="w")
        if top:
            c.create_text(SX1 - 24, y + 8, text=f"오늘 주로 {LABEL_KO.get(top, top)}", font=FONT_S,
                          fill=LCD_INK, anchor="e")

    # ================================================================ 그리기 루프
    def animate(self):
        now = time.time()
        t = now - self.t0
        c = self.egg
        c.delete("all")
        self.draw_egg(c, t)
        if self.mode == "home":
            self.draw_home(c, t, now)
        elif self.mode == "mind":
            self.draw_mind(c)
        else:
            self.draw_log(c)
        dot = "#4FAF6A" if self.connected else "#E07A9A"
        c.create_oval(SX1 - 8, SY0 - 26, SX1 + 2, SY0 - 16, fill=dot, outline=WHITE, width=2)
        if random.random() < 0.02:
            self.blink_until = now + 0.15
        self.root.after(50, self.animate)

    # ================================================================ 말풍선
    def bubble(self, text, mine, caption=None):
        w = max(self.chat.winfo_width(), W)
        maxw = int(w * 0.64)
        fill, fg = (ME, WHITE) if mine else (BUDDY, INK)
        t = self.chat.create_text(0, 0, text=text, font=FONT, fill=fg, width=maxw - 28, anchor="nw")
        x0, y0, x1, y1 = self.chat.bbox(t)
        bw, bh = (x1 - x0) + 28, (y1 - y0) + 18
        left = w - bw - 16 if mine else 54
        top = self.y
        items = [t]
        if not mine:
            items.append(self.chat.create_oval(12, top, 46, top + 34, fill=LCD, outline=LCD_EDGE, width=2))
            mini = compose("kid", "happy", "cat", True)
            tag = f"av{top}{random.random()}"
            draw_pixels(self.chat, [row[2:13] for row in mini[2:14]], 18, top + 6, 2,
                        {"#": LCD_INK, "o": LCD_LIGHT, "*": PINK}, tag=tag)
            items.append(tag)
        items.append(round_rect(self.chat, left, top, left + bw, top + bh, 16, fill=fill,
                                outline="" if mine else EDGE, width=2))
        if mine:
            items.append(self.chat.create_polygon(left + bw - 14, top + bh - 2, left + bw + 6, top + bh + 4,
                                                  left + bw - 4, top + bh - 12, fill=fill, outline=""))
        else:
            items.append(self.chat.create_polygon(left + 12, top + bh - 2, left - 6, top + bh + 4,
                                                  left + 2, top + bh - 12, fill=fill, outline=""))
        self.chat.coords(t, left + 14, top + 9)
        self.chat.tag_raise(t)
        self.y = top + max(bh, 34) + 8
        if caption:
            items.append(self.chat.create_text(left + bw if mine else left, self.y, text=caption, font=FONT_XS,
                                               fill=SUB, anchor="ne" if mine else "nw"))
            self.y += 16
        self.y += 6
        self.chat.configure(scrollregion=(0, 0, w, self.y + 10))
        self.chat.yview_moveto(1.0)
        return items

    def say_buddy(self, text, caption=None):
        if self.waiting:
            self.pending.append(text)
            return
        self.bubble(text, mine=False, caption=caption)
        self.hint(text)

    # ================================================================ 보내기
    def send(self):
        self.clear_placeholder()
        text = self.entry.get().strip()
        if not text or self.waiting:
            return
        self.entry.delete(0, "end")
        self.my_items = self.bubble(text, mine=True)
        self.y_after_me = self.y
        typing = self.bubble("···", mine=False)
        self.waiting = True
        self.bar.itemconfigure(self.send_btn, fill=EDGE)

        def work():
            try:
                res = http_json("/chat", {"text": text})
            except Exception as e:
                res = {"error": str(e)}
            self.root.after(0, lambda: self.on_reply(res, typing))

        threading.Thread(target=work, daemon=True).start()

    def on_reply(self, res, typing):
        for item in typing:
            self.chat.delete(item)
        self.y = self.y_after_me
        self.waiting = False
        self.bar.itemconfigure(self.send_btn, fill=PINK)
        if "error" in res:
            self.say_buddy(f"파이랑 연결이 안 돼… ({PI_HOST})")
        else:
            probs = res.get("probs", {})
            top = max(probs, key=probs.get) if probs else "neutral"
            w = max(self.chat.winfo_width(), W)
            self.chat.create_text(w - 18, self.y - 10,
                                  text=f"{LABEL_KO.get(top, top)} {probs.get(top, 0):.0%} · {res.get('latency', 0):.1f}초 · "
                                       + ("맥 판정" if res.get("backend") == "mac" else "파이 판정"),
                                  font=FONT_XS, fill=SUB, anchor="ne")
            self.y += 10
            why = res.get("why") or []
            self.say_buddy(res.get("reply", "응응!"), caption=("버디 상태: " + ", ".join(why)) if why else None)
        for text in self.pending:
            self.bubble(text, mine=False)
        self.pending = []

    # ================================================================ 상태 받아오기
    def poll(self):
        def work():
            try:
                snap = http_json(f"/state?since={self.last_id or 0}", timeout=3)
            except Exception:
                snap = None
            self.root.after(0, lambda: self.on_state(snap))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(1000, self.poll)

    def on_state(self, snap):
        if snap is None:
            self.connected = False
            return
        self.connected = True
        self.status = snap.get("status") or self.status
        self.fuzzy = snap.get("fuzzy") or self.fuzzy
        if self.last_id is None:
            self.last_id = snap.get("last_id", 0)
            return
        for ev in snap.get("events", []):
            self.last_id = max(self.last_id, ev["id"])
            key = ev["key"]
            if key in LINES:                      # user_* 는 파이 답변으로 대신함
                self.say_buddy(random.choice(LINES[key]))
            if key in EVENT_FACE:
                self.face, self.face_until = EVENT_FACE[key], time.time() + 3
                if EVENT_FACE[key][3]:
                    self.effect, self.effect_until = EVENT_FACE[key][3], time.time() + 2
            if self.mode == "log":
                self.fetch_report()


if __name__ == "__main__":
    root = tk.Tk()
    BuddyChat(root)
    root.mainloop()
