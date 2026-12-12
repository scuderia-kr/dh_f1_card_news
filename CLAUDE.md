# scuderia.kr 썸네일 자동화

인스타그램 계정 scuderia.kr의 페라리 F1 카드뉴스 표지(1080×1350)를 매일 만드는 저장소.
`python -m pipeline.build`가 전체 흐름이고, GitHub Actions(`.github/workflows/daily.yml`)가 매일 실행한다.

## 꼭 지킬 규칙
- 인물 표기: 바수르(바쇠르 금지), 르끌레르(샤를 르끌레르 금지), 해밀턴(루이스 해밀턴 금지).
- 제목은 공백·문장부호 포함 22자 이하("페라리 내부 주도권, 해밀턴에게 넘어갔나"가 최대), 두 줄, `*단어*`가 빨간색.
- 폰트는 Gmarket Sans Bold만. 레이어 순서: 사진 → 하단 블랙 딤 → 상단바 → 제목.
- 사진 1순위는 Scuderia Ferrari 공식 사진(최근 3개월), 없으면 기사 이미지. 원본보다 확대하지 않는다.
- 제목에 인물이 없으면 팀·축하·머신 사진.
- 순위는 언급 매체 수와 최초 보도 시각으로만 정한다(반응 수치 안 씀).

## 구조
- `pipeline/news.py` RSS 수집 · `editor.py` Claude(찌라시 검색, 이슈 묶기, 제목, 순위) · `photos.py` 공식 사진 목록·분류·선택
- `pipeline/render.py`와 `web/index.html`의 캔버스 렌더러는 같은 수치를 쓴다. 한쪽을 고치면 다른 쪽도.
- 결과 페이지는 `gh-pages` 브랜치(매번 덮어씀). `site/data/photos.json`에 사진 분류 기록이 남는다.
- Claude 없이 시험: `python -m pipeline.build --mock tests/fixture.json --dry-mail`
