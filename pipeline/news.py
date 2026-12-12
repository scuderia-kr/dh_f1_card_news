"""F1 뉴스 RSS를 모아 페라리 관련 기사만 남겨요."""
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from . import config


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": config.UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _text(el, *names):
    for n in names:
        for child in el:
            tag = child.tag.split("}")[-1]
            if tag == n:
                if n == "link" and child.get("href"):
                    return child.get("href")
                return (child.text or "").strip()
    return ""


def _date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _clean(s, n=400):
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    return re.sub(r"\s+", " ", s).strip()[:n]


def parse_feed(source, raw):
    root = ET.fromstring(raw)
    out = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        out.append({
            "source": source,
            "title": _clean(_text(el, "title"), 300),
            "url": _text(el, "link", "guid"),
            "published": _date(_text(el, "pubDate", "published", "updated", "date")),
            "summary": _clean(_text(el, "description", "summary", "encoded")),
        })
    return out


def collect(now=None, hours=config.COLLECT_HOURS, log=print):
    now = now or datetime.now(timezone.utc)

    def one(item):
        name, url = item
        try:
            return parse_feed(name, fetch(url))
        except Exception as e:  # 피드 하나가 죽어도 나머지는 계속
            log(f"  피드 실패 {name}: {e}")
            return []

    with ThreadPoolExecutor(8) as ex:
        items = [a for chunk in ex.map(one, config.FEEDS.items()) for a in chunk]
    seen, keep = set(), []
    for a in items:
        if not a["published"] or not a["url"] or a["url"] in seen:
            continue
        age = (now - a["published"]).total_seconds() / 3600
        hay = (a["title"] + " " + a["summary"]).lower()
        if 0 <= age <= hours and any(k in hay for k in config.KEYWORDS):
            seen.add(a["url"])
            keep.append(a)
    keep.sort(key=lambda a: a["published"])
    log(f"  기사 {len(items)}건 중 페라리 관련 {len(keep)}건 ({hours}시간)")
    return keep
