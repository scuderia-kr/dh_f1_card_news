"""사진 고르기.

1순위: Scuderia Ferrari 공식 사이트(ferrari.com) 최근 3개월 기사 사진 (원본 최대 3000px).
       Claude가 사진마다 누가 나오는지(르끌레르/해밀턴/바수르/팀) 한 번만 보고 기록해 둬요.
2순위: 이슈 기사들의 대표 이미지(og:image) 중 화질이 충분한 것.
"""
import io
import json
import re
from datetime import datetime, timedelta, timezone

from PIL import Image

from . import config, render
from .news import fetch

S7 = "https://ferrari.scene7.com/is/image/ferrari/"
LISTING = ("https://www.ferrari.com/en-EN/formula1/news.news-listing.model.json"
           "?limit={limit}&skip={skip}&excludeChannels=corporate")
# 기사 본문 사진은 보통 날짜로 시작하는 파일 이름 (예: 261206_R23_ABUDHABI_DP_FGO00532)
PHOTO_NAME = re.compile(r"^(\d{6}|\d{8})_[A-Za-z0-9_-]+$")
MIN_SIDE = 1400  # 4:5로 잘랐을 때 확대 없이 쓰려면 이 정도는 필요


def _catalog_path():
    return config.SITE / "data" / "photos.json"


def load_catalog():
    p = _catalog_path()
    return json.loads(p.read_text()) if p.exists() else {"articles": {}, "photos": {}}


def save_catalog(cat):
    p = _catalog_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cat, ensure_ascii=False, indent=1))


def _imageprops(name):
    txt = fetch(S7 + name + "?req=imageprops", timeout=15).decode("utf-8", "replace")
    w = re.search(r"image\.width=(\d+)", txt)
    h = re.search(r"image\.height=(\d+)", txt)
    return (int(w.group(1)), int(h.group(1))) if w and h else (0, 0)


def refresh(cat, now, log=print):
    """최근 3개월 공식 기사의 사진 이름을 모아요 (이미 본 기사는 건너뜀)."""
    cutoff = now - timedelta(days=90)
    for skip in (0, 40, 80):
        try:
            data = json.loads(fetch(LISTING.format(limit=40, skip=skip)))
        except Exception as e:
            log(f"  공식 기사 목록 실패: {e}")
            break
        news = data.get("news", [])
        old = False
        for n in news:
            try:
                date = datetime.fromisoformat(n["labelPrefix"].replace("Z", "+00:00"))
            except (KeyError, ValueError):
                continue
            if date < cutoff:
                old = True
                continue
            url = n["href"]
            if url in cat["articles"]:
                continue
            try:
                html = fetch(url).decode("utf-8", "replace")
            except Exception as e:
                log(f"  기사 실패 {url}: {e}")
                continue
            names = sorted({m for m in re.findall(r"ferrari\.scene7\.com/is/image/ferrari/([A-Za-z0-9_-]+)", html)
                            if PHOTO_NAME.match(m)})
            cat["articles"][url] = {"date": date.isoformat(), "title": n.get("maintitle", ""), "photos": names}
            for name in names:
                cat["photos"].setdefault(name, {"article": url, "date": date.isoformat()})
        if old or len(news) < 40:
            break
    # 3개월 지난 사진은 목록에서 정리
    for name in [k for k, v in cat["photos"].items() if v["date"] < cutoff.isoformat()]:
        del cat["photos"][name]
    for url in [k for k, v in cat["articles"].items() if v["date"] < cutoff.isoformat()]:
        del cat["articles"][url]
    for name, p in cat["photos"].items():
        if "w" not in p:
            try:
                p["w"], p["h"] = _imageprops(name)
            except Exception:
                p["w"] = p["h"] = 0
    log(f"  공식 사진 {len(cat['photos'])}장 (최근 3개월)")


TAG_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["images"], "properties": {
    "images": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["index", "people", "scene", "usable", "fx", "fy"], "properties": {
            "index": {"type": "integer"},
            "people": {"type": "array", "items": {"type": "string", "enum": list(config.PEOPLE)}},
            "scene": {"type": "string", "enum": ["portrait", "car", "team", "celebration", "other"]},
            "usable": {"type": "boolean"},
            "fx": {"type": "number"}, "fy": {"type": "number"}}}}}}

TAG_PROMPT = """These are Scuderia Ferrari F1 press photos, numbered from 0. For each photo return:
- people: which of these clearly appear: leclerc (Charles Leclerc), hamilton (Lewis Hamilton), vasseur (team principal Fred Vasseur).
  If only a car is visible, count the driver when the race number is readable (16 = leclerc, 44 = hamilton).
- scene: portrait (one person is the main subject), car (car on track/in pit), team (crew, garage, group, team photo),
  celebration (podium, trophy, cheering), other.
- usable: false if blurry, mostly text/graphics, a logo card, or nothing recognisable.
- fx, fy: where the main subject (the face, or the car) is, as fractions of width and height (0 to 1)."""


def tag_new(client, cat, log=print, batch=8):
    from .editor import _ask
    todo = [n for n, p in cat["photos"].items()
            if "people" not in p and min(p.get("w", 0), p.get("h", 0)) >= MIN_SIDE]
    for i in range(0, len(todo), batch):
        names = todo[i:i + batch]
        content = []
        for k, name in enumerate(names):
            content += [{"type": "text", "text": f"Photo {k}:"},
                        {"type": "image", "source": {"type": "url", "url": f"{S7}{name}?wid=768&fmt=jpg&qlt=80"}}]
        content.append({"type": "text", "text": TAG_PROMPT})
        try:
            res = _ask(client, "You label sports photos accurately. If unsure who someone is, leave them out.",
                       content, TAG_SCHEMA, effort="low")["images"]
        except Exception as e:
            log(f"  사진 분류 실패: {e}")
            continue
        for r in res:
            if 0 <= r["index"] < len(names):
                p = cat["photos"][names[r["index"]]]
                p.update(people=r["people"], scene=r["scene"], usable=r["usable"],
                         fx=min(1, max(0, r["fx"])), fy=min(1, max(0, r["fy"])))
    if todo:
        log(f"  새 사진 {len(todo)}장 분류")


def tag_heuristic(cat):
    """Claude 없이 시험할 때: 기사 주소로 대충 추정."""
    for p in cat["photos"].values():
        if "people" in p:
            continue
        url = p["article"].lower()
        people = [k for k in config.PEOPLE if k in url]
        p.update(people=people, scene="portrait" if people else "car",
                 usable=min(p.get("w", 0), p.get("h", 0)) >= MIN_SIDE, fx=0.5, fy=0.4)


def choose(cat, issue, used, n=3, generic=False):
    """이슈에 맞는 사진 n장. 제목 속 인물이 있으면 그 인물, 없으면(또는 generic) 팀·축하·차 사진."""
    want = set() if generic else set(issue.get("people") or [])
    pool = [(k, p) for k, p in cat["photos"].items() if p.get("usable")]
    pool.sort(key=lambda kp: kp[1]["date"], reverse=True)  # 최신 먼저
    if want:
        groups = {who: [kp for kp in pool if who in kp[1]["people"]] for who in want}
        # 인물별로 돌아가며, 인물 사진(portrait)을 먼저
        for who in groups:
            groups[who].sort(key=lambda kp: (kp[1]["scene"] != "portrait", kp[1]["people"] != [who]))
        order, seen = [], set()
        while any(groups.values()):
            for who in sorted(groups):
                while groups[who]:
                    kp = groups[who].pop(0)
                    if kp[0] not in seen:
                        seen.add(kp[0])
                        order.append(kp)
                        break
    else:
        rank = {"team": 0, "celebration": 1, "car": 2, "portrait": 3, "other": 4}
        order = sorted(pool, key=lambda kp: (rank[kp[1]["scene"]], len(kp[1]["people"]) == 1))
    fresh = [kp for kp in order if kp[0] not in used]
    picks = (fresh + [kp for kp in order if kp[0] in used])[:n]
    return [{"kind": "official", "name": k, "fx": p["fx"], "fy": p["fy"], "zoom": 1,
             "credit": "Scuderia Ferrari 공식 · " + p["date"][:10],
             "about": "+".join(config.PEOPLE_KO[w] for w in p["people"]) or {"team": "팀", "celebration": "축하",
                       "car": "머신"}.get(p["scene"], p["scene"]),
             "link": p["article"]} for k, p in picks]


def og_fallback(issue, n, log=print):
    """공식 사진이 모자랄 때: 이슈 기사들의 대표 이미지 중 큰 것."""
    out = []
    for s in issue.get("sources", []):
        if len(out) >= n:
            break
        try:
            html = fetch(s["url"]).decode("utf-8", "replace")
        except Exception:
            continue
        m = re.search(r'<meta[^>]+(?:property|name)="(?:og:image|twitter:image)"[^>]+content="([^"]+)"', html) \
            or re.search(r'<meta[^>]+content="([^"]+)"[^>]+(?:property|name)="(?:og:image|twitter:image)"', html)
        if not m:
            continue
        url = m.group(1).replace("&amp;", "&")
        if "racingnews365" in url:
            url = url.split("?")[0]  # 쿼리 없이 받으면 원본 크기
        elif "crash.net" in url:
            url = url.split("?")[0] + "?width=3000"  # 16:9로 자르지 않은 큰 사진
        out.append({"kind": "web", "url": url, "fx": 0.5, "fy": 0.4, "zoom": 1,
                    "credit": s["source"] + " 기사 이미지", "about": "기사 대표 이미지", "link": s["url"]})
    return out


def download(pick):
    """사진을 받아 PIL 이미지로. 공식 사진은 3000px로 받고, 안 되면 조금 작게 다시 시도."""
    if pick["kind"] == "official":
        urls = [f"{S7}{pick['name']}?wid={w}&fmt=jpg&qlt=92" for w in (3000, 2400, 2000)]
    else:
        urls = [pick["url"]]
    cache = config.WORK / "photos"
    cache.mkdir(parents=True, exist_ok=True)
    key = re.sub(r"[^A-Za-z0-9_.-]", "_", pick.get("name") or pick["url"])[-120:]
    path = cache / (key + ".jpg")
    if not path.exists():
        err = None
        for url in urls:
            try:
                img = Image.open(io.BytesIO(fetch(url, timeout=60))).convert("RGB")
                break
            except Exception as e:
                err = e
        else:
            raise err
        img.save(path, quality=94)
    img = Image.open(path)
    if pick["kind"] == "web" and max(render.W / img.width, render.H / img.height) > 1.05:
        raise ValueError(f"화질 부족 {img.width}x{img.height}")  # 확대해야 하는 사진은 안 씀
    return img
