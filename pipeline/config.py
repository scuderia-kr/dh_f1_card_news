"""설정과 규칙. 바꾸고 싶은 값은 대부분 여기 있어요."""
import os
from datetime import timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
WEB = ROOT / "web"                                          # 웹 페이지 원본
SITE = Path(os.environ.get("SCUD_SITE", ROOT / "site"))    # 매일 만들어지는 페이지 (gh-pages 브랜치)
WORK = Path(os.environ.get("SCUD_WORK", ROOT / ".work"))  # 커밋하지 않는 작업 폴더

KST = timezone(timedelta(hours=9))
MODEL = "claude-opus-5-5"
UA = "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/131 Safari/537.36"

# 뉴스 수집
COLLECT_HOURS = 96   # 이만큼 거슬러 올라가 기사를 모아 '최초 보도' 시각을 판단
FRESH_HOURS = 48     # 이 안에 기사가 하나도 없는 이슈는 오늘 소재에서 제외
STALE_HOURS = 72     # 최초 보도가 이보다 오래된 이슈는 '늦은 이야기'로 보고 제외
TOP_N, RUMOR_N = 3, 2
KEEP_DAYS = 14       # 웹 페이지에 남겨 둘 날짜 수
DEDUP_DAYS = 7       # 지난 7일 동안 다룬 기사·이슈·사진은 다시 쓰지 않아요

FEEDS = {
    "Autosport": "https://www.autosport.com/rss/f1/news/",
    "Motorsport.com": "https://www.motorsport.com/rss/f1/news/",
    "PlanetF1": "https://www.planetf1.com/feed",
    "Crash.net": "https://www.crash.net/rss/f1",
    "F1i": "https://f1i.com/feed",
    "Formula1.com": "https://www.formula1.com/en/latest/all.xml",
    "GPFans": "https://www.gpfans.com/en/rss.xml",
    "The Race": "https://www.the-race.com/feed/",
    "Sportskeeda": "https://www.sportskeeda.com/feed/f1",
    "EssentiallySports": "https://www.essentiallysports.com/category/f1/feed/",
    "F1 Oversteer": "https://www.f1oversteer.com/feed/",
    "Motorsport Week": "https://www.motorsportweek.com/feed/",
    "Motorsport-Magazin": "https://www.motorsport-magazin.com/rss/formel1.xml",
    "Formu1a.uno": "https://www.formu1a.uno/feed/",
    "FormulaPassion": "https://www.formulapassion.it/feed",
}
KEYWORDS = ("ferrari", "leclerc", "hamilton", "vasseur", "maranello", "scuderia",
            "lewis", "charles", "fred ")

# 제목 규칙
TITLE_REF = "페라리 내부 주도권, 해밀턴에게 넘어갔나"   # 이 길이가 최대
TITLE_MAX = len(TITLE_REF)                          # 공백·문장부호 포함 글자 수
NAME_FIX = {"바쇠르": "바수르", "샤를 르끌레르": "르끌레르", "루이스 해밀턴": "해밀턴",
            "프레드 바수르": "바수르", "르클레르": "르끌레르"}
PEOPLE = ("leclerc", "hamilton", "vasseur")
PEOPLE_KO = {"leclerc": "르끌레르", "hamilton": "해밀턴", "vasseur": "바수르"}
