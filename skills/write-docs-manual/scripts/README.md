# 메뉴얼 Word 만들기 스크립트

HTML 목업으로 쓴 메뉴얼을 Word(.docx)로 옮기고, 그림에 표시를 그리는 도구 네 개다.

| 스크립트 | 하는 일 | 필요한 것 |
|---|---|---|
| `build_docx.py` | 목업 HTML → .docx(표지 · 목차 · 본문) | Python 3.9+ (표준 라이브러리만) |
| `patch_docx_chapters.py` | 이미 있는 .docx 에서 고른 장만 새 빌드의 같은 장으로 바꾼다 | Python 3.9+ (표준 라이브러리만) |
| `update_docx.ps1` | Word 로 열어 쪽 나누기를 다듬고 목차 쪽 번호를 채운다. PDF 도 낸다 | Windows, Microsoft Word(데스크톱) |
| `compose.cjs` | 화면 캡처 · 사진에 빨간 상자와 노란 바탕 번호 글씨를 그린다 | Node.js 18+, Playwright(Chromium) |

Playwright 설치: `npm install playwright` 다음 `npx playwright install chromium`.
다른 곳에 설치한 Playwright 를 쓰려면 `--playwright <node_modules/playwright 경로>` 또는 환경 변수 `PLAYWRIGHT_PATH` 로 알려 준다.

## 1. 처음 만들 때

```powershell
python build_docx.py 목업.html 원고.docx --title "장치 A 사용 매뉴얼" --version 1.0.0 --date 2026-01-15 --author "작성 팀"
powershell -ExecutionPolicy Bypass -File update_docx.ps1 -In 원고.docx -Out 매뉴얼.docx -Pdf 매뉴얼.pdf
```

- 입력: 목업 HTML. 구조는 `../templates/mockup-skeleton.html` 머리 주석에 있다. 그림 경로는 HTML 파일 기준이다.
- 출력: `원고.docx`(목차 쪽 번호가 비어 있음) → `매뉴얼.docx` · `매뉴얼.pdf`(쪽 다듬기 · 목차 갱신 끝).
- 서식: A4, 여백 위아래 907 · 좌우 1020 twips, 맑은 고딕 10.5pt, 아래 가운데 쪽 번호(표지 제외).
  단계 「1)」, 하위 항목 「①」, 주의 상자는 노란 바탕(FFF2CC) · 테두리(E6A700) · 굵은 갈색 글자(80340D),
  안내 상자는 회색 바탕(F2F2F2) · 테두리(7F7F7F). 그림 높이는 9.7 cm 를 넘지 않는다. 장마다 새 쪽에서 시작한다.
- Word 에 들어가지 않는 것: 작성 메모(`aside.memo`), `.mockup-only`, 그림 캡션, 목업 목차(`.toc`).
- 여러 목업을 이어 붙이기: `--append 다른목업.html` (여러 번). `--append 다른목업.html::5` 는 그 목업의 5장만.
- Word 가 없을 때: `--update-fields-on-open` 을 붙여 만들면 Word · LibreOffice 가 열 때 목차를 갱신하라고 묻는다. 쪽 다듬기는 하지 않는다.

### 자기 틀(표지 · 머리글 · 바닥글)을 쓸 때

`--template 틀.docx` 를 주면 그 파일의 첫 페이지 나누기 앞까지를 표지로 쓴다. 표지 글에 `{{TITLE}}` · `{{VERSION}}` ·
`{{DATE}}` · `{{AUTHOR}}` 를 적어 두면 인자 값으로 바뀐다. 자리 표시는 한 번에 입력한다(Word 가 글자를 여러 조각으로
나누면 바뀌지 않는다). 틀의 문서 속성(제목 · 작성자)은 인자 값으로 덮어쓰고, 표지에서 쓰지 않는 그림은 뺀다.

## 2. 이미 있는 Word 를 고칠 때 — 바뀐 장만 바꿔 끼운다

사람이 Word 에서 고친 곳을 지키려고, 전체를 다시 만들지 않고 바뀐 장만 바꾼다.

```powershell
python build_docx.py 목업.html 새빌드.docx --title "장치 A 사용 매뉴얼"
python patch_docx_chapters.py 매뉴얼.docx 새빌드.docx 매뉴얼.docx --chapters 2,5
powershell -ExecutionPolicy Bypass -File update_docx.ps1 -In 매뉴얼.docx -Out 매뉴얼.docx -Pdf 매뉴얼.pdf -Chapters "2,5"
```

- 장 번호는 장 제목의 「N.」이다. 부록 1 은 `A1`. 기존 파일에 없는 장은 맨 끝에 덧붙인다.
- 출력 파일이 이미 있으면 쓰기 전에 `backup/`(출력 파일 옆, `--backup-dir` 로 바꿈)에 복사한다.
- 쓴 뒤 바꾼 장 밖의 글을 기존 파일과 비교한다. 다르면 경고를 내고 종료 코드 1 로 끝난다.
- 표지는 바꾸지 않는다. 버전 · 날짜가 바뀌면 Word 에서 표지를 직접 고친다.

## 3. 그림에 표시 그리기

```powershell
node compose.cjs --spec marks.json --raw raw --out annotated            # 전부
node compose.cjs --spec marks.json --raw raw --out annotated 그림이름    # 고른 그림만
```

- 입력: 정의 파일(JSON)과 원본 폴더의 `<이름>.png`(화면) 또는 `<이름>.jpg`(사진).
- 출력: 같은 이름 · 형식으로 `--out` 폴더에. `--raw` · `--out` 을 빼면 정의 파일 옆 `raw/` · `annotated/`.
- 정의 형식은 `compose.cjs` 머리 주석에 있다. 예: `../templates/compose-example.json`
  (`node compose.cjs --spec ../templates/compose-example.json --raw ../templates --out 결과폴더`).

## 확인

저장소 맨 위에서 `python -m unittest discover -s tests` 를 돌린다. Playwright 가 없으면 그림 그리기 시험은 건너뛴다.
