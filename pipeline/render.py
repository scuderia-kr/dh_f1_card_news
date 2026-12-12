"""스쿠데리아 매거진 썸네일 렌더러 (1080x1350).

순서: 배경 사진(cover, 초점 fx/fy) -> 하단 블랙 딤 -> 상단바 -> 제목(Gmarket Sans Bold).
제목에서 *단어* 는 빨간색(#DF2222), \n 은 줄바꿈.

웹 페이지(web/index.html)의 캔버스 렌더러와 같은 수치를 써요. 한쪽을 고치면 다른 쪽도 고쳐야 해요.
"""
import re
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from . import config

W, H = 1080, 1350
X0, MAXW = 78, 1080 - 78 * 2
BASE, PITCH, SIZE, TRACK = 1111, 112, 80, -2
RED, WHITE = (223, 34, 34), (255, 255, 255)


def parse(title):
    lines, line, red = [], [], False
    for ch in title:
        if ch == "*":
            red = not red
        elif ch == "\n":
            lines.append(line)
            line = []
        else:
            line.append((ch, red))
    lines.append(line)
    return lines


def width(font, chars):
    return sum(font.getlength(c) + TRACK for c, _ in chars)


def wrap(font, lines):
    out = []
    for ln in lines:
        words, cur = [], []
        for c in ln:
            if c[0] == " ":
                words.append(cur)
                cur = []
            else:
                cur.append(c)
        words.append(cur)
        row = []
        for w in words:
            test = row + [(" ", False)] + w if row else w
            if row and width(font, test) > MAXW:
                out.append(row)
                row = w
            else:
                row = test
        out.append(row)
    return out


def cover(img, fx, fy, zoom):
    s = max(W / img.width, H / img.height) * zoom
    dw, dh = round(img.width * s), round(img.height * s)
    img = img.resize((dw, dh), Image.LANCZOS)
    x = min(0, max(W - dw, round(W / 2 - fx * dw)))
    y = min(0, max(H - dh, round(H / 2 - fy * dh)))
    return img.crop((-x, -y, -x + W, -y + H)), s


@lru_cache(None)
def font(size):
    return ImageFont.truetype(str(config.ASSETS / "fonts/GmarketSansTTFBold.ttf"), size)


def plain(title):
    return title.replace("*", "").replace("\n", " ")


BREAK_AFTER = ',.?!"”\'…'


def _w(text):
    return width(font(SIZE), [(c, False) for c in text.replace("*", "")])


def balance(title):
    """두 줄 길이가 비슷하도록 띄어쓰기 자리에서만 줄을 나눠요. 단어 중간에서는 절대 끊지 않아요.

    문장부호(쉼표·따옴표) 뒤에서 끊으면 조금 우대하고, 빨간 강조(*...*) 한가운데서 끊는 건 피해요.
    띄어쓰기가 없으면 그대로 한 줄로 두고, 넘치면 check_title이 잡아요.
    """
    flat = re.sub(r"\s+", " ", title.replace("\n", " ")).strip()
    best = None
    for i, ch in enumerate(flat):
        if ch != " ":
            continue
        a, b = flat[:i], flat[i + 1:]
        wa, wb = _w(a), _w(b)
        if max(wa, wb) > MAXW:
            continue
        cost = abs(wa - wb)
        if a.replace("*", "")[-1:] in BREAK_AFTER:
            cost -= 50
        if a.count("*") % 2:  # 강조 구간을 가르는 자리
            cost += 120
        if best is None or cost < best[0]:
            best = (cost, a, b)
    return f"{best[1]}\n{best[2]}" if best else flat


def check_title(title):
    """제목 규칙 검사. 문제가 없으면 None, 있으면 이유를 돌려줘요."""
    p = plain(title)
    if len(p) > config.TITLE_MAX:
        return f"{len(p)}자 (최대 {config.TITLE_MAX}자)"
    if title.count("*") % 2:
        return "* 짝이 맞지 않음"
    lines = title.split("\n")
    if len(lines) > 2:
        return "3줄 이상"
    if len(lines) == 1:
        return "띄어쓰기가 없어 두 줄로 나눌 수 없음"
    ws = [_w(ln) for ln in lines]
    if max(ws) > MAXW:
        return f"한 줄이 너무 김 ({round(max(ws))}px > {MAXW}px)"
    if min(ws) < 0.6 * max(ws):
        return "두 줄 길이 차이가 큼 (띄어쓰기 위치를 바꾸거나 단어를 바꿔 비슷하게)"
    for bad in config.NAME_FIX:
        if bad in title:
            return f"'{bad}' 표기 금지"
    return None


def render(item):
    src = (item["img"] if "img" in item else Image.open(item["image"])).convert("RGB")
    base, scale = cover(src, item.get("fx", 0.5), item.get("fy", 0.45), item.get("zoom", 1))
    canvas = base.convert("RGBA")
    dim = Image.open(config.ASSETS / "img/dim.png").convert("RGBA")
    canvas.alpha_composite(dim, (0, H - dim.height))
    top = Image.open(config.ASSETS / "img/topbar.png").convert("RGBA")
    canvas.alpha_composite(top, (58, 72))
    size, pitch = SIZE, PITCH
    while True:
        f = font(size)
        rows = wrap(f, parse(item["title"]))
        if len(rows) <= 3 or size <= 60:
            break
        size -= 6
        pitch = round(size * 1.4)
    d = ImageDraw.Draw(canvas)
    for i, row in enumerate(rows):
        x, y = X0, BASE - (len(rows) - 1 - i) * pitch
        for c, red in row:
            d.text((x, y), c, font=f, fill=RED if red else WHITE, anchor="ls")
            x += f.getlength(c) + TRACK
    return canvas.convert("RGB"), scale

