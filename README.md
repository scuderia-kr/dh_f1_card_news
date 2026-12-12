# 스쿠데리아 썸네일 자동화 (scuderia.kr)

매일 아침 7시(한국 시간)에 GitHub 서버가 알아서 돌아요. 노트북은 꺼져 있어도 돼요.

1. F1 뉴스 15곳의 RSS에서 페라리·르끌레르·해밀턴·바수르 기사를 모아요 (지난 96시간).
2. Claude가 웹 검색으로 찌라시(확인 안 된 소문·내부자 주장)를 더 찾아요.
3. Claude가 같은 이야기끼리 묶고 이슈마다 제목 3개를 지어요 (최대 22자, "페라리 내부 주도권, 해밀턴에게 넘어갔나" 길이).
4. 순위: **언급한 매체 수**가 많을수록 위, **최초 보도가 오래될수록** 아래 (72시간 넘으면 제외).
   소재 3개 + 찌라시 2개를 고르고, 나머지는 '다른 이슈'로 쌓아요.
5. 사진: Scuderia Ferrari 공식 사이트 최근 3개월 사진 중 제목 속 인물이 나온 사진.
   인물이 없는 제목은 팀·축하·머신 사진. 공식 사진이 모자라면 기사 대표 이미지(확대 없이 쓸 수 있을 때만).
6. 이슈마다 사진 3장 × 제목 3개 = 9장, 모두 45장을 만들어 메일로 보내고 웹 페이지에 올려요.

웹 페이지(휴대폰용)에서는 '직접 선택하기'로 다른 이슈를 골라 → 제목 3개 중 선택·수정 → 내 사진 올리기 → 생성하기 → 저장할 수 있어요.

## 처음 한 번만 설정하기

### 1. 저장소 만들기
GitHub에서 새 저장소를 만들고 이 폴더의 파일을 모두 올려요. 무료 계정에서 웹 페이지(GitHub Pages)를 쓰려면 **Public** 저장소여야 해요.

### 2. 비밀값 넣기
저장소 → Settings → Secrets and variables → Actions → New repository secret

| 이름 | 값 |
|---|---|
| `ANTHROPIC_API_KEY` | Claude API 키 (console.anthropic.com → API Keys) |
| `GMAIL_USER` | (선택) 메일을 보낼 Gmail 주소 |
| `GMAIL_APP_PASSWORD` | (선택) Gmail 앱 비밀번호 16자리 (Google 계정 → 보안 → 2단계 인증을 켠 뒤 '앱 비밀번호') |
| `MAIL_TO` | (선택) 받을 메일 주소 |
| `SITE_PASSWORD` | 웹 페이지 비밀번호 4자리 (숫자) |

비밀값은 저장소가 Public이어도 다른 사람에게 보이지 않아요.

### 3. 첫 실행
저장소 → Actions → "매일 썸네일 만들기" → Run workflow. 5~10분 뒤 메일이 와요.
휴대폰에서도 GitHub 웹(github.com)에 로그인하면 같은 버튼으로 언제든 다시 만들 수 있어요.

### 4. 웹 페이지 켜기
첫 실행이 끝나면 Settings → Pages → Branch를 `gh-pages` / `(root)`로 저장해요.
주소: `https://<내 아이디>.github.io/<저장소 이름>/` (메일에도 링크가 들어가요)

## 바꾸고 싶을 때
- 실행 시각: `.github/workflows/daily.yml`의 `cron` (UTC 기준, 22시 = 한국 7시)
- 뉴스 출처, 개수, 기간, 제목 길이, 인물 표기: `pipeline/config.py`
- 제목 말투와 규칙: `pipeline/editor.py`의 `TITLE_RULES`
- 썸네일 디자인 수치: `pipeline/render.py`와 `web/index.html`의 렌더러 (둘 다 고쳐야 해요)

## 비용
Claude API 사용료가 들어요. 하루 한 번 실행 기준 대략 수백 원~1천 원대로 추정해요 (첫날은 사진 분류 때문에 조금 더). 실제 금액은 console.anthropic.com에서 확인하세요.

## 알아 둘 점
- X(트위터)는 로그인 없이 읽을 수 없어서 직접 긁지 않아요. 대신 Claude 웹 검색으로 X·이탈리아·독일 매체 찌라시를 찾아요.
- 반응 수치(좋아요·리트윗)는 쓰지 않아요. 언급 매체 수와 최초 보도 시각만으로 판단해요.
- 웹 페이지 비밀번호는 지나가는 사람을 막는 잠금이에요. 공개 저장소의 GitHub Pages라서 파일 주소를 정확히 아는 사람은 비밀번호 없이도 사진·데이터를 열 수 있고, 4자리는 마음먹으면 풀 수 있어요.
- 사진 저작권은 원 출처(Scuderia Ferrari, 각 매체)에 있어요.

## 시험 실행 (내 컴퓨터)
```bash
pip install -r requirements.txt
python -m pipeline.build --mock tests/fixture.json --dry-mail   # Claude·메일 없이
python -m http.server -d site 8000                              # http://localhost:8000
```
