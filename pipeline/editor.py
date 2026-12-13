"""Claude로 찌라시 검색, 이슈 묶기, 제목 짓기를 해요.

순위는 코드가 정해요(rank): 많이 언급될수록 위, 최초 보도가 오래될수록 아래.
"""
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse


from . import config
from .render import balance, check_title

BETAS = ["server-side-fallback-2026-07-01"]


def _ask(client, system, content, schema, tools=None, effort="high"):
    """구조화된 JSON 답을 받아요. 웹 검색 도구가 멈추면(pause_turn) 이어서 진행해요."""
    kwargs = dict(
        model=config.MODEL,
        max_tokens=32000,
        system=system,
        thinking={"type": "adaptive"},
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        betas=BETAS,
        fallbacks="default",  # 안전 필터로 거절되면 서버가 다른 모델로 다시 시도
    )
    if tools:
        kwargs["tools"] = tools
    messages = [{"role": "user", "content": content}]
    for _ in range(8):
        with client.beta.messages.stream(messages=messages, **kwargs) as stream:
            resp = stream.get_final_message()
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Claude가 요청을 거절했어요: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Claude 답이 너무 길어서 잘렸어요")
    texts = [b.text for b in resp.content if b.type == "text"]
    for t in reversed(texts):  # 검색 도중의 짧은 글 말고 마지막 JSON
        try:
            return json.loads(t)
        except json.JSONDecodeError:
            continue
    return json.loads("".join(texts))


def _obj(props, required=None):
    return {"type": "object", "properties": props,
            "required": required or list(props), "additionalProperties": False}


STR = {"type": "string"}

RUMOR_SCHEMA = _obj({"items": {"type": "array", "items": _obj({
    "title": STR, "source": STR, "url": STR, "published": STR, "summary": STR})}})

RUMOR_SYSTEM = """You research Formula 1 news for a Korean Instagram account about Scuderia Ferrari.
Only report things you actually found in search results, with their real URL. Never invent a story, a quote or a link."""


def search_rumors(client, now, log=print):
    day = now.astimezone(config.KST).strftime("%Y-%m-%d %H:%M KST")
    prompt = f"""It is {day}. Find rumours, unconfirmed reports and paddock gossip about Scuderia Ferrari,
Charles Leclerc, Lewis Hamilton or Fred Vasseur published in the last 48 hours: insider claims on X (Twitter),
the Italian press (Corriere dello Sport, Gazzetta dello Sport, Autosprint, Formu1a.uno, FormulaPassion), the
German press (Auto Motor und Sport, Bild, Motorsport-Magazin) and English outlets.
Typical topics: contracts, driver or staff moves, internal tension, car development secrets, management changes.
Return each story once (the earliest report you found), with its publish date as ISO 8601 if you know it,
otherwise an empty string. Skip anything older than 48 hours."""
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 8}]
    try:
        items = _ask(client, RUMOR_SYSTEM, prompt, RUMOR_SCHEMA, tools=tools)["items"]
    except Exception as e:  # 찌라시 검색이 실패해도 일반 뉴스는 계속 만든다
        log(f"  찌라시 검색 실패: {e}")
        return []
    out = []
    for it in items:
        try:
            pub = datetime.fromisoformat(it["published"].replace("Z", "+00:00"))
            if not pub.tzinfo:
                pub = pub.replace(tzinfo=timezone.utc)
        except ValueError:
            pub = now
        out.append({"source": it["source"], "title": it["title"], "url": it["url"],
                    "published": pub, "summary": it["summary"], "via": "search"})
    log(f"  찌라시 검색 {len(out)}건")
    return out


PEOPLE = {"type": "array", "items": {"type": "string", "enum": list(config.PEOPLE)}}
ISSUE_SCHEMA = _obj({"issues": {"type": "array", "items": _obj({
    "head": STR, "summary": STR,
    "kind": {"type": "string", "enum": ["news", "rumor"]},
    "people": PEOPLE,
    "article_ids": {"type": "array", "items": {"type": "integer"}},
    "titles": {"type": "array", "items": STR},
    "repeat_of": STR,
})}})

TITLE_RULES = f"""제목 규칙 (꼭 지키기):
- 한국어. 공백과 문장부호를 포함해 {config.TITLE_MAX}자 이하. 기준: "{config.TITLE_REF}" 보다 길면 안 됨.
- 두 줄로 쓰고, 줄을 나눌 자리에 \\n 을 넣기. 두 줄의 길이(글자 폭)가 비슷해야 해요.
- \\n 은 뜻이 한 번 끊기는 띄어쓰기 자리에만. 단어 중간이나 한 덩어리 표현 안에서 끊지 않기.
  나쁜 예: `해밀턴 "엔진만 좋\\n았다면, 챔피언"` (단어 중간), `해밀턴 "2년\\n반 젊어졌다"` (2년 반이 갈림), `해밀턴, 겨울\\n동안 준비` (겨울 동안이 갈림)
  좋은 예: `해밀턴 "엔진만\\n좋았다면 *챔피언*"`, `페라리 내부 *주도권*,\\n해밀턴에게 넘어갔나`
  길이를 맞추기 어렵다면 단어를 바꿔서라도 비슷하게.
- 가장 중요한 단어 하나를 *별표*로 감싸기 (빨간색으로 표시됨). 예: "해밀턴, \\"페라리 *30마력* 부족하다\\""
- 인물 표기: 바수르(바쇠르 금지), 르끌레르(샤를 르끌레르 금지), 해밀턴(루이스 해밀턴 금지). 이름만 쓰기.
- 형식 예시: 인용형 `빌뇌브 "정치 싸움,\\n해밀턴이 *한 수 위*"` / 질문형 `페라리 내부 *주도권*,\\n해밀턴에게 넘어갔나` / 요약형 `해밀턴의 2027 숙제,\\n결국 *파워유닛*`
- 세 버전은 서로 다른 형식으로. 기사에 없는 말을 따옴표로 지어내지 않기."""

ISSUE_SYSTEM = f"""너는 스쿠데리아 페라리 소식을 전하는 한국 인스타그램 계정(scuderia.kr)의 편집자야.
기사 목록을 같은 이야기끼리 묶어 '이슈'로 만들고, 이슈마다 썸네일 제목 3개를 지어.

{TITLE_RULES}"""


def _line(i, a):
    t = a["published"].astimezone(config.KST).strftime("%m-%d %H:%M")
    tag = " [웹 검색: 찌라시 후보]" if a.get("via") == "search" else ""
    return f"[{i}] {t} KST | {a['source']} | {a['title']} — {a['summary'][:220]}{tag}"


def make_issues(client, articles, prev=(), log=print):
    listing = "\n".join(_line(i, a) for i, a in enumerate(articles))
    prev_list = "\n".join(f"- {h}" for h in prev) or "(없음)"
    prompt = f"""아래는 지난 며칠간 나온 F1 기사 목록이야. 페라리·르끌레르·해밀턴·바수르와 직접 관련된 기사만 써.

할 일:
1. 같은 이야기를 다룬 기사를 하나의 이슈로 묶기 (article_ids에 번호). 관련 없는 기사는 버리기.
2. kind: 확인된 사실·공식 발언·경기 결과는 "news", 확인되지 않은 소문·내부자 주장·추측 보도·이적설은 "rumor".
3. head: 이슈를 한국어 한 줄로 (35자 이내). summary: 한국어 2문장.
4. people: 제목에 등장하는 인물 (leclerc, hamilton, vasseur 중). 제목에 이 세 사람이 없으면 빈 배열.
5. titles: 제목 3개.
6. repeat_of: 아래 '이전에 이미 다룬 이슈'와 같은 이야기면 그 이슈의 제목을 그대로 적기. 새 이야기면 빈 문자열.
   같은 인물이라도 새 사건·새 발언·새 결과라면 새 이야기. 같은 사건을 다른 매체가 뒤늦게 옮기거나 덧붙인 정도면 같은 이야기.

이전에 이미 다룬 이슈 (최근 며칠):
{prev_list}

기사 목록:
{listing}"""
    issues = _ask(client, ISSUE_SYSTEM, prompt, ISSUE_SCHEMA)["issues"]
    issues = [x for x in issues if x["article_ids"]]
    _fix_titles(client, issues, log)
    log(f"  이슈 {len(issues)}개")
    return issues


FIX_SCHEMA = _obj({"fixes": {"type": "array", "items": _obj({
    "key": STR, "title": STR})}})


def _normalize(t):
    for bad, good in config.NAME_FIX.items():
        t = t.replace(bad, good)
    t = t.replace("\\n", "\n")
    if "\n" in t:  # Claude가 정한 자리(뜻이 끊기는 곳)를 그대로 쓰고, 길이 균형은 check_title이 검사
        return "\n".join(re.sub(r"\s+", " ", ln).strip() for ln in t.split("\n") if ln.strip())
    return balance(t)  # 줄바꿈이 없을 때만 자동으로 나눔


def _fix_titles(client, issues, log):
    for x in issues:
        x["titles"] = [_normalize(t) for t in x["titles"]][:3]
    for round_ in range(3):
        bad = {}
        for i, x in enumerate(issues):
            while len(x["titles"]) < 3:
                x["titles"].append(x["titles"][-1] if x["titles"] else x["head"])
            for j, t in enumerate(x["titles"]):
                why = check_title(t)
                if why:
                    bad[f"{i}-{j}"] = (x, j, t, why)
        if not bad:
            return
        log(f"  제목 다시 쓰기 {len(bad)}개 ({round_ + 1}회차)")
        ask = "\n".join(f'{k}: "{t}" → 문제: {why} / 이슈: {x["head"]}'
                        for k, (x, j, t, why) in bad.items())
        try:
            fixes = _ask(client, ISSUE_SYSTEM,
                         f"아래 제목들이 규칙에 맞지 않아. 같은 뜻을 살려 규칙에 맞게 다시 써줘. key는 그대로.\n\n{ask}",
                         FIX_SCHEMA, effort="medium")["fixes"]
        except Exception as e:
            log(f"  제목 다시 쓰기 실패: {e}")
            return
        for f in fixes:
            if f["key"] in bad:
                x, j, _, _ = bad[f["key"]]
                x["titles"][j] = _normalize(f["title"])


def _domain(url):
    return urlparse(url).netloc.removeprefix("www.")


def rank(issues, articles, now):
    """언급 매체 수와 최초 보도 시각으로 점수를 매겨요."""
    out = []
    for x in issues:
        arts = [articles[i] for i in x["article_ids"] if 0 <= i < len(articles)]
        if not arts:
            continue
        arts.sort(key=lambda a: a["published"])
        first = arts[0]["published"]
        latest = arts[-1]["published"]
        age = (now - first).total_seconds() / 3600
        fresh = (now - latest).total_seconds() / 3600 <= config.FRESH_HOURS
        sources = {_domain(a["url"]) or a["source"] for a in arts}
        n = len(sources)
        # 하루 안이면 그대로, 72시간까지 0.4배로 줄이고, 그보다 오래되면 제외
        decay = 1.0 if age <= 24 else max(0.4, 1 - 0.6 * (age - 24) / (config.STALE_HOURS - 24))
        stale = age > config.STALE_HOURS
        x.update(
            mentions=n, first=first.astimezone(config.KST).isoformat(timespec="minutes"),
            first_source=arts[0]["source"], age_hours=round(age, 1),
            score=0 if (stale or not fresh) else round(n * decay, 2),
            excluded=("최초 보도가 오래됨" if stale else "48시간 안 새 기사 없음" if not fresh else ""),
            sources=[{"source": a["source"], "title": a["title"], "url": a["url"],
                      "published": a["published"].astimezone(config.KST).isoformat(timespec="minutes")}
                     for a in arts],
        )
        out.append(x)
    out.sort(key=lambda x: (-x["score"], -x["mentions"], x["age_hours"]))
    live = [x for x in out if x["score"] > 0]
    top = [x for x in live if x["kind"] == "news"][:config.TOP_N]
    rumors = [x for x in live if x["kind"] == "rumor"][:config.RUMOR_N]
    chosen = {id(x) for x in top + rumors}
    others = [x for x in out if id(x) not in chosen]
    return top, rumors, others
