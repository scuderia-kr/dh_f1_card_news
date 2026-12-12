"""Gmail로 썸네일과 출처를 보내요.

필요한 환경 변수(GitHub Secrets): GMAIL_USER, GMAIL_APP_PASSWORD, MAIL_TO
첨부가 많으면 메일 한 통 한도(25MB)를 넘지 않게 나눠 보내요.
"""
import html
import os
import smtplib
from email.message import EmailMessage

LIMIT = 17 * 1024 * 1024  # base64로 늘어나는 것까지 감안한 첨부 합계 상한


def _section(title, issues, pages_url):
    if not issues:
        return ""
    out = [f"<h2 style='margin:28px 0 8px'>{html.escape(title)}</h2>"]
    for x in issues:
        out.append(f"<h3 style='margin:18px 0 4px'>{html.escape(x['label'])} · {html.escape(x['head'])}</h3>")
        out.append(f"<p style='margin:0 0 6px;color:#555'>{html.escape(x['summary'])}<br>"
                   f"언급 {x['mentions']}곳 · 최초 보도 {html.escape(x['first'][5:16].replace('T', ' '))} "
                   f"({html.escape(x['first_source'])})</p>")
        out.append("<p style='margin:0 0 4px'><b>제목</b><br>" + "<br>".join(
            f"{i + 1}. {html.escape(t.replace('*', '').replace(chr(10), ' '))}" for i, t in enumerate(x["titles"])) + "</p>")
        out.append("<p style='margin:0 0 4px'><b>사진</b><br>" + "<br>".join(
            f"{'abc'[i]}. {html.escape(p['about'])} — <a href='{html.escape(p['link'])}'>{html.escape(p['credit'])}</a>"
            for i, p in enumerate(x["photos"])) + "</p>")
        out.append("<p style='margin:0'><b>출처</b><br>" + "<br>".join(
            f"<a href='{html.escape(s['url'])}'>{html.escape(s['source'])}</a> {html.escape(s['published'][5:16].replace('T', ' '))} "
            f"— {html.escape(s['title'])}" for s in x["sources"]) + "</p>")
    return "\n".join(out)


def body(day, top, rumors, others, pages_url):
    link = f"<p><a href='{html.escape(pages_url)}'>웹에서 보기 · 다른 이슈로 직접 만들기</a></p>" if pages_url else ""
    rest = "".join(f"<li>{html.escape(x['head'])} (언급 {x['mentions']}곳)</li>" for x in others[:15])
    return f"""<div style="font-family:-apple-system,'Apple SD Gothic Neo',sans-serif;font-size:15px;line-height:1.6">
<h1 style="font-size:22px;margin:0 0 6px">스쿠데리아 썸네일 · {html.escape(day)}</h1>
<p style="margin:0;color:#555">파일 이름: 순위-사진(a/b/c)-제목(1/2/3).jpg · 1080×1350</p>{link}
{_section("오늘의 소재", top, pages_url)}
{_section("찌라시", rumors, pages_url)}
<h2 style='margin:28px 0 8px'>다른 이슈</h2><ul>{rest or '<li>없음</li>'}</ul></div>"""


def send(day, html_body, files, log=print, dry_dir=None):
    """files: [(파일 이름, bytes)]. dry_dir가 있으면 보내지 않고 .eml로 저장."""
    user, pw, to = (os.environ.get(k) for k in ("GMAIL_USER", "GMAIL_APP_PASSWORD", "MAIL_TO"))
    batches, cur, size = [], [], 0
    for f in files:
        if cur and size + len(f[1]) > LIMIT:
            batches.append(cur)
            cur, size = [], 0
        cur.append(f)
        size += len(f[1])
    batches.append(cur)
    msgs = []
    for i, batch in enumerate(batches):
        m = EmailMessage()
        part = f" ({i + 1}/{len(batches)})" if len(batches) > 1 else ""
        m["Subject"] = f"[scuderia.kr] {day} 썸네일{part}"
        m["From"] = user or "scuderia-bot@example.com"
        m["To"] = to or "me@example.com"
        m.set_content("HTML 메일을 볼 수 있는 앱에서 열어 주세요.")
        m.add_alternative(html_body if i == 0 else f"<p>{html.escape(day)} 썸네일 이어서 보냄{part}</p>", subtype="html")
        for name, data in batch:
            m.add_attachment(data, maintype="image", subtype="jpeg", filename=name)
        msgs.append(m)
    if dry_dir:
        dry_dir.mkdir(parents=True, exist_ok=True)
        for i, m in enumerate(msgs):
            (dry_dir / f"mail-{i + 1}.eml").write_bytes(bytes(m))
        log(f"  메일 {len(msgs)}통을 파일로 저장 (발송 안 함)")
        return
    if not (user and pw and to):
        log("  메일 설정(GMAIL_USER / GMAIL_APP_PASSWORD / MAIL_TO)이 없어 발송을 건너뜀")
        return
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=120) as s:
        s.login(user, pw)
        for m in msgs:
            s.send_message(m)
    log(f"  메일 {len(msgs)}통 발송, 첨부 {len(files)}장")
