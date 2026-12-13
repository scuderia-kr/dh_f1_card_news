"""하루치 소재를 만들어요: 뉴스 수집 → 이슈·제목 → 사진 → 썸네일 → 웹 페이지 → 메일.

  python -m pipeline.build                 # 실제 실행 (ANTHROPIC_API_KEY 필요)
  python -m pipeline.build --mock FILE     # Claude 없이 시험 (이슈를 파일에서 읽음)
  python -m pipeline.build --dry-mail      # 메일을 보내지 않고 .work/mail-*.eml 로 저장
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
from datetime import datetime, timezone

from PIL import Image

from . import config, editor, mailer, news, photos, render


def log(*a):
    print(*a, flush=True)


def _jpeg(img, q):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=q, subsampling=0 if q >= 90 else 2, optimize=True)
    return buf.getvalue()


def web_copy(img):
    """웹 페이지용 사진: 1.5배 확대해도 화질이 버티는 크기까지만 줄여서 저장."""
    s = max(render.W / img.width, render.H / img.height) * 1.5
    if s < 1:
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    return _jpeg(img.convert("RGB"), 84)


def load_mock(path):
    fx = json.loads(open(path).read())
    arts = []
    for a in fx["articles"]:
        a = dict(a)
        a["published"] = datetime.fromisoformat(a["published"])
        arts.append(a)
    return arts, fx["issues"], datetime.fromisoformat(fx["now"]) if fx.get("now") else None


def prepare_site():
    site = config.SITE
    site.mkdir(parents=True, exist_ok=True)
    shutil.copytree(config.WEB, site, dirs_exist_ok=True)
    (site / ".nojekyll").write_text("")
    # 웹 페이지 비밀번호: 비밀번호 자체는 넣지 않고 해시만 넣어요
    pw = os.environ.get("SITE_PASSWORD", "").strip()
    gate = hashlib.sha256(("scuderia.kr:" + pw).encode()).hexdigest() if pw else ""
    page = site / "index.html"
    page.write_text(page.read_text().replace("__GATE__", gate))
    return site


def history(site, day, n_days=config.DEDUP_DAYS):
    """지난 며칠 동안 이미 다룬 기사 주소, 이슈 제목, 쓴 사진."""
    h = {"urls": set(), "heads": [], "photos": []}
    root = site / "days"
    if not root.exists():
        return h
    days = sorted((d.name for d in root.iterdir() if d.is_dir() and d.name < day), reverse=True)[:n_days]
    for d in days:
        try:
            data = json.loads((root / d / "data.json").read_text())
        except Exception:
            continue
        for k in ("top", "rumors", "others"):
            for x in data.get(k, []):
                h["urls"].update(s["url"] for s in x.get("sources", []))
                h["heads"].append(f"{d} {x['head']}")
        for x in data.get("top", []) + data.get("rumors", []):
            h["photos"] += x.get("photos", [])
    return h


def used_photo_keys(prev_photos, cat):
    """지난 날 쓴 사진. 예전 기록엔 key가 없어서 기사 주소·초점 위치로 공식 사진을 찾아요."""
    keys = set()
    for p in prev_photos:
        if p.get("key"):
            keys.add(p["key"])
        elif "기사 이미지" in p.get("credit", ""):
            keys.add("link:" + p.get("link", ""))
        else:
            for name, c in cat["photos"].items():
                if c.get("article") == p.get("link") and abs(c["fx"] - p["fx"]) < 1e-6 and abs(c["fy"] - p["fy"]) < 1e-6:
                    keys.add(name)
    return keys


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock")
    ap.add_argument("--dry-mail", action="store_true")
    ap.add_argument("--no-mail", action="store_true")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    client = None
    if args.mock:
        arts, issues, mock_now = load_mock(args.mock)
        now = mock_now or now
    day = now.astimezone(config.KST).strftime("%Y-%m-%d")
    site = prepare_site()
    out = site / "days" / day
    if out.exists():
        shutil.rmtree(out)
    (out / "p").mkdir(parents=True)

    prev = history(site, day)
    log(f"[{day}] 1. 뉴스 수집 (지난 {config.DEDUP_DAYS}일 기사 {len(prev['urls'])}건·이슈 {len(prev['heads'])}개는 빼요)")
    if not args.mock:
        import anthropic
        client = anthropic.Anthropic()
        arts = news.collect(now, log=log)
        seen = {a["url"] for a in arts}
        arts += [a for a in editor.search_rumors(client, now, log=log) if a["url"] not in seen]
        before = len(arts)
        arts = [a for a in arts if a["url"] not in prev["urls"]]
        log(f"  지난 날 이미 모은 기사 {before - len(arts)}건 제외 → {len(arts)}건")
        log("2. 이슈 묶기와 제목")
        issues = editor.make_issues(client, arts, prev=prev["heads"], log=log)
    # 중복 제거: 지난 날 모은 기사는 빼고, 지난 날 다룬 이야기와 같은 이슈도 빼요
    kept = []
    for x in issues:
        x["article_ids"] = [i for i in x["article_ids"] if 0 <= i < len(arts) and arts[i]["url"] not in prev["urls"]]
        if x.get("repeat_of"):
            log(f"  지난 날 다룬 이슈라 제외: {x['head']} (= {x['repeat_of']})")
        elif x["article_ids"]:
            kept.append(x)
    issues = kept
    for x in issues:  # 두 줄 균형 맞추기 (단어 중간에서 끊지 않음)
        x["titles"] = [editor._normalize(t) for t in x["titles"]]
    top, rumors, others = editor.rank(issues, arts, now)
    for i, x in enumerate(top):
        x.update(id=f"t{i + 1}", label=f"{i + 1}위", tag=str(i + 1))
    for i, x in enumerate(rumors):
        x.update(id=f"r{i + 1}", label=f"찌라시 {i + 1}", tag=f"R{i + 1}")
    for i, x in enumerate(others):
        x.update(id=f"o{i + 1}", label="", tag="")
    log(f"  소재 {len(top)}개, 찌라시 {len(rumors)}개, 다른 이슈 {len(others)}개")

    log("3. 사진")
    cat = photos.load_catalog()
    photos.refresh(cat, now, log=log)
    if client:
        photos.tag_new(client, cat, log=log)
    else:
        photos.tag_heuristic(cat)
    photos.save_catalog(cat)

    log("4. 썸네일")
    used, files, mmdd = used_photo_keys(prev["photos"], cat), [], day[5:].replace("-", "")
    log(f"  지난 날 쓴 사진 {len(used)}장은 빼요")
    for x in top + rumors:
        # 공식 인물 사진 → 기사 대표 이미지 → 공식 팀·머신 사진 순으로, 3장이 될 때까지
        picks = photos.choose(cat, x, used, n=6)
        picks += photos.og_fallback(x, 3, log=log)
        picks += photos.choose(cat, x, used, n=6, generic=True)
        x["photos"], tried = [], set()
        for p in picks:
            key = p.get("name") or p.get("url")
            # 오늘 다른 이슈에 쓴 사진, 지난 날 쓴 사진은 다시 쓰지 않음
            if key in tried or key in used or (p["kind"] == "web" and "link:" + p.get("link", "") in used):
                continue
            tried.add(key)
            try:
                img = photos.download(p)
            except Exception as e:
                log(f"  사진 건너뜀 {key[-60:]}: {e}")
                if p["kind"] == "official":
                    cat["photos"][p["name"]]["usable"] = False
                continue
            used.add(key)
            p["key"] = key
            letter = "abc"[len(x["photos"])]
            p["file"] = f"p/{x['id']}{letter}.jpg"
            (out / p["file"]).write_bytes(web_copy(img))
            scale = 0
            for ti, title in enumerate(x["titles"]):
                rendered, scale = render.render({"img": img, "fx": p["fx"], "fy": p["fy"],
                                                 "zoom": p["zoom"], "title": title})
                if letter == "a" and ti < 2:  # 매일 기본안: 이슈마다 사진 1장 × 제목 2개
                    files.append((f"scuderia_{mmdd}_{x['tag']}-{letter}-{ti + 1}.jpg", _jpeg(rendered, 90)))
            p["upscaled"] = scale > 1.02
            x["photos"].append({k: v for k, v in p.items() if k in (
                "file", "fx", "fy", "zoom", "credit", "about", "link", "upscaled", "key")})
            if len(x["photos"]) == 3:
                break
        log(f"  {x['label']}: 사진 {len(x['photos'])}장 · {x['head']}")
    photos.save_catalog(cat)

    log("5. 웹 페이지")
    keep = ("id", "tag", "label", "head", "summary", "kind", "people", "mentions", "first", "first_source",
            "age_hours", "score", "excluded", "sources", "titles", "photos")
    data = {"date": day, "generated": now.astimezone(config.KST).isoformat(timespec="minutes"),
            "title_max": config.TITLE_MAX,
            **{k: [{f: x[f] for f in keep if f in x} for x in v]
               for k, v in (("top", top), ("rumors", rumors), ("others", others))}}
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    days = sorted((d.name for d in (site / "days").iterdir() if d.is_dir()), reverse=True)
    for old in days[config.KEEP_DAYS:]:
        shutil.rmtree(site / "days" / old)
    (site / "days" / "index.json").write_text(json.dumps(days[:config.KEEP_DAYS]))

    log("6. 메일")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    pages = os.environ.get("PAGES_URL") or (
        f"https://{repo.split('/')[0]}.github.io/{repo.split('/')[1]}/" if "/" in repo else "")
    if args.no_mail:
        log("  건너뜀")
    else:
        html_body = mailer.body(day, top, rumors, others, pages)
        mailer.send(day, html_body, files, log=log, dry_dir=config.WORK if args.dry_mail else None)
    log(f"끝: 썸네일 {len(files)}장")
    return 0


if __name__ == "__main__":
    sys.exit(main())
