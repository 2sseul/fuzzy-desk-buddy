"""데스크 버디 v3 캐릭터 도트 미리보기 (아두이노 코드와 같은 합성 규칙)"""
from PIL import Image, ImageDraw

STAGES = {
    # Lv1~2 아기: 동그란 찹쌀떡 + 머리 위 새싹
    "baby": [
        "......##.......",
        ".......#.......",
        "....#######....",
        "..##.......##..",
        ".#...........#.",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        ".#...........#.",
        "..##.......##..",
        "....#######....",
        "...............",
        "...............",
    ],
    # Lv3~5 어린이: 작은 귀가 쫑긋
    "kid": [
        "...............",
        "...............",
        ".##.........##.",
        "#..#########..#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        ".#...........#.",
        "..##.......##..",
        "....#######....",
        "...............",
        "...............",
    ],
    # Lv6~8 어른: 긴 귀 + 방울 목걸이
    "adult": [
        ".#...........#.",
        ".##.........##.",
        ".#.#.......#.#.",
        "#...#######...#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        ".#...........#.",
        "..###########..",
        "......###......",
        "...............",
        "...............",
    ],
    # Lv9 왕: 어른 + 왕관
    "king": [
        ".#...#.#.#...#.",
        ".##..#####..##.",
        ".#.#.......#.#.",
        "#...#######...#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        "#.............#",
        ".#...........#.",
        "..###########..",
        "......###......",
        "...............",
        "...............",
    ],
}
BASE = STAGES["kid"]
FEET = ["...##.....##...", "....##...##...."]

# 눈: 3x5 (왼쪽 눈 기준, 오른쪽은 좌우 반전)
EYES = {
    "open":  ["...", ".##", ".##", ".##", "..."],
    "blink": ["...", "...", "...", ".##", "..."],
    "happy": ["...", ".#.", "#.#", "...", "..."],
    "sleep": ["...", "...", "#.#", ".#.", "..."],
    "sad":   ["..#", ".#.", "...", ".##", ".##"],
    "angry": ["#..", ".#.", "...", ".##", ".##"],
    "wow":   ["###", "#.#", "#.#", "###", "..."],
    "love":  ["...", "#.#", "###", ".#.", "..."],
    "dizzy": ["...", "#.#", ".#.", "#.#", "..."],
    "lookL": ["...", "##.", "##.", "##.", "..."],   # 반전 안 함
    "lookR": ["...", ".##", ".##", ".##", "..."],
}
NO_MIRROR = {"lookL", "lookR"}
MOUTH = {
    "cat":   [".....", "#.#.#", ".#.#."],
    "smile": ["#...#", ".###.", "....."],
    "grin":  ["#####", ".###.", "....."],
    "frown": [".....", ".###.", "#...#"],
    "o":     [".###.", ".#.#.", ".###."],
    "flat":  [".....", ".###.", "....."],
    "nomA":  [".###.", "#...#", ".###."],
    "nomB":  [".....", ".###.", "....."],
    "wavy":  [".....", ".#.#.", "#.#.#"],
}

def compose(eye, mouth, blush=False, foot=0, stage="kid"):
    g = [list(r) for r in STAGES[stage]]
    g[14] = list(FEET[foot])
    e = EYES[eye]
    for r in range(5):
        for c in range(3):
            if e[r][c] == "#":
                g[3 + r][2 + c] = "#"
                cc = c if eye in NO_MIRROR else 2 - c
                g[3 + r][10 + cc] = "#"
    m = MOUTH[mouth]
    for r in range(3):
        for c in range(5):
            if m[r][c] == "#":
                g[9 + r][5 + c] = "#"
    if blush:
        for c in (2, 3, 11, 12):
            g[8][c] = "#"
    return ["".join(r) for r in g]

HEART = [".....", ".#.#.", "#####", "#####", ".###.", "..#..", ".....", "....."]
RICE  = [".....", "..#..", ".###.", "#####", "#...#", "#####", ".....", "....."]
BLOCK = ["#####"] * 8
DOT   = [".....", ".....", ".....", "..#..", ".....", ".....", ".....", "....."]

PX, GAP = 6, 2
CW, CH = 5 * PX + GAP * 2, 8 * PX + GAP * 2
BG, ON, OFF = (30, 70, 200), (235, 245, 255), (45, 90, 215)
from PIL import ImageFont
TXT_FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 40)
KO_FONT = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 22, index=1)

def render_lcd(grid):
    """grid[2][16]: 도트 칸은 8줄 문자열 리스트, 글자 칸은 문자 하나(str)"""
    img = Image.new("RGB", (16 * CW + 20, 2 * CH + 20), BG)
    d = ImageDraw.Draw(img)
    for row in range(2):
        for col in range(16):
            ox, oy = 10 + col * CW + GAP, 10 + row * CH + GAP
            cell = grid[row][col]
            bmp = cell if isinstance(cell, list) else None
            for r in range(8):
                for c in range(5):
                    on = bmp is not None and bmp[r][c] == "#"
                    d.rectangle([ox + c * PX, oy + r * PX, ox + c * PX + PX - 2, oy + r * PX + PX - 2],
                                fill=ON if on else OFF)
            if isinstance(cell, str) and cell.strip():
                d.text((ox + 15, oy + 24), cell, fill=ON, font=TXT_FONT, anchor="mm")
    return img

def blank_grid():
    return [[None] * 16 for _ in range(2)]

def put_sprite(grid, sprite, x):
    for b in range(2):
        for c in range(3):
            grid[b][x + c] = [sprite[b * 8 + i][c * 5:(c + 1) * 5] for i in range(8)]

def put_text(grid, row, col, text):
    for i, ch in enumerate(text):
        if col + i < 16:
            grid[row][col + i] = ch

def meters(heart, rice):
    out = [HEART] + [BLOCK if i < heart else DOT for i in range(4)]
    out += [RICE] + [BLOCK if i < rice else DOT for i in range(4)]
    return out

def screen(sprite, x, heart, rice, text, extra=()):
    g = blank_grid()
    put_sprite(g, sprite, x)
    for i, cell in enumerate(meters(heart, rice)):
        g[0][6 + i] = cell
    put_text(g, 1, 6, text)
    for (row, col, bmp) in extra:
        g[row][col] = bmp
    return g

def sheet(items, path, cols=2):
    tiles = []
    for name, g in items:
        lcd = render_lcd(g)
        t = Image.new("RGB", (lcd.width, lcd.height + 40), (248, 248, 250))
        t.paste(lcd, (0, 40))
        ImageDraw.Draw(t).text((10, 8), name, fill=(30, 30, 40), font=KO_FONT)
        tiles.append(t)
    W, H = tiles[0].width, tiles[0].height
    rows = (len(tiles) + cols - 1) // cols
    out = Image.new("RGB", (cols * W + 10 * (cols + 1), rows * H + (rows + 1) * 15), (248, 248, 250))
    for i, t in enumerate(tiles):
        out.paste(t, (10 + (i % cols) * (W + 10), 15 + (i // cols) * (H + 15)))
    out.save(path)

if __name__ == "__main__":
    items = [
        ("Lv1~2 아기", screen(compose("open", "cat", stage="baby"), 1, 3, 3, "Lv1")),
        ("Lv3~5 어린이", screen(compose("open", "cat", stage="kid"), 1, 3, 3, "Lv3")),
        ("Lv6~8 어른", screen(compose("open", "cat", stage="adult"), 1, 3, 3, "Lv6")),
        ("Lv9 왕", screen(compose("open", "cat", stage="king"), 1, 3, 3, "Lv9")),
        ("진화!", screen(compose("wow", "grin", True, stage="adult"), 1, 4, 3, "evolved!", [(0, 4, HEART)])),
        ("쓰다듬기 (아기)", screen(compose("love", "smile", True, stage="baby"), 1, 4, 3, "purr~", [(0, 4, HEART)])),
        ("밥 먹기 (어린이)", screen(compose("happy", "nomA", stage="kid"), 0, 3, 4, "nom nom!", [(1, 3, RICE)])),
        ("잠 (어른)", screen(compose("sleep", "o", stage="adult"), 1, 3, 2, "zzZ")),
    ]
    sheet(items, "preview.png")
    print("ok")
