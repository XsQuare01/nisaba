# rubric-review — 전문가 검토 에이전트에게 루브릭으로 판정받는다

`nisaba:rubric-review`는 사용자가 `nisaba:rubric-reviewer` 에이전트를 직접 부를 수 있게 만든 스킬이다. 에이전트는 `/` 목록에 뜨지 않아서, 사용자는 이 스킬을 통해 전문가 검토만 따로 돌린다. `cold-read`와 반대로, 이 스킬은 에이전트에게 자료를 되도록 많이 넘긴다. 검토자가 근거를 직접 열어 대조해야 판정할 수 있기 때문이다.

- 정의 파일: [`skills/rubric-review/SKILL.md`](../../skills/rubric-review/SKILL.md)
- 부르는 에이전트: `nisaba:rubric-reviewer`
- 실행하는 스크립트: `check_numbers.py`, `review_state.py`. 둘 다 이 스킬 폴더가 아니라 `skills/write-explainer/scripts/`에 있다.

## 낱말

- **루브릭:** `skills/write-explainer/references/review-rubric.md`에 적힌 검토 범주 L1–L7과 P. L1 문체, L2 설명 흐름, L3 용어·어체 일관성, L4 표현 정렬, L5 제목, L6 출처 충실성, L7 정확성·근거, P 게시 화면이다. 범주별 설명은 [write-explainer.md](write-explainer.md)의 표에 있다.
- **근거 기준:** `skills/write-explainer/references/claims-evidence.md`. 주장마다 근거 상태(측정 · 계산 · 가정값 · 코드 사실 · 가설 · 확인 못 함)를 어떻게 정하고 본문에서 어떻게 보여야 하는지 적은 문서다.
- **심각도:** 지적마다 붙는 표시. 🔴는 사실·논증·수치가 틀렸거나 독자를 오해로 이끄는 것, 🟡는 독자가 막히거나 검증이 끝나지 않은 것, 🟢는 참고다(`review-rubric.md`). 이 스킬은 🔴이나 🟡이 하나라도 있으면 「미해결」로 본다.
- **`source unavailable`:** 범주 L6의 판정 가운데 하나. 검토자가 출처를 열지 못했다는 뜻이고 🟡로 센다. 출처를 열어 맞다고 확인했을 때만 `verified`(🟢)로 적는다.

## 불리는 조건

- Claude가 스스로 부를 때: `description`에 「사용자가 "전문가 검토 돌려 줘", "루브릭으로 봐 줘"라고 하거나 /nisaba:rubric-review로 부를 때 쓴다.」라고 적혀 있다.
- 사용자가 부를 때: `/nisaba:rubric-review <글 파일이나 글 폴더> [근거 자료 경로...]`. 인자 모양은 frontmatter의 `argument-hint`에 있다.
- `write-explainer` 흐름 중에 불리면 그 스킬 5단계의 규칙도 함께 따른다.

## 흐름

SKILL.md의 3단계 전부다.

### 1. 넘길 자료 모으기

아래 표는 스킬이 모으는 자료 전부다. 경로는 모두 절대 경로로 바꿔 넘긴다.

| 자료 | 어디서 | 없을 때 |
| --- | --- | --- |
| 글 | 인자가 파일이면 그 파일, 폴더면 `page.md`(여러 페이지면 모두) | 대화에서 작업 중인 글. 그것도 없으면 묻는다 |
| 그림 | 본문이 가리키는 이미지 경로 | — |
| 스펙 | 글 폴더의 `spec.md`. 주장 근거 표와 판단 질문의 기대 답까지 그대로 넘긴다 | 넘기지 않는다 |
| 루브릭과 근거 기준 | `../write-explainer/references/review-rubric.md`, `../write-explainer/references/claims-evidence.md` | — |
| 숫자 검사 결과 | 글 폴더에 `numbers.json`이 있으면 스크립트를 먼저 돌린다(아래) | 넘기지 않는다 |
| 근거 자료 경로 | 인자로 받은 경로, 스펙의 주장 근거 표에 적힌 출처, 본문 참고 절의 출처 | 없는 채로 넘기고, L6이 `source unavailable`로 나온다고 사용자에게 알린다 |
| 게시 화면 | 렌더된 페이지 정보 | 넘기지 않는다. 이때 범주 P는 보지 않는다 |

숫자 검사는 에이전트를 부르기 전에 돌린다. 출력은 `reviews/` 폴더가 있으면 거기에, 없으면 임시 폴더에 저장한다.

```
python <이 스킬 폴더>/../write-explainer/scripts/check_numbers.py --doc <글 파일> --numbers numbers.json
```

`check_numbers.py`는 `numbers.json`의 계산식이나 명령으로 숫자를 다시 계산해 본문 표기값과 비교하고, 목록에 없는 본문 숫자를 「미등록 숫자」로 뽑는다(자세한 동작은 [write-explainer.md](write-explainer.md)). 에이전트는 이 출력에서 미등록 숫자 가운데 수량 주장인 것을 골라 근거를 묻는다(루브릭 L7).

### 2. 에이전트 부르기

- `Agent` 도구를 `subagent_type: "nisaba:rubric-reviewer"`로 부른다. 프롬프트에는 1단계 자료의 절대 경로를 종류별로 나눠 적는다.
- 이 에이전트를 쓸 수 없으면 `agents/rubric-reviewer.md` 본문을 general-purpose 서브에이전트 프롬프트 앞에 붙인다.

### 3. 기록하고 보고하기

글 폴더에 `reviews/state.json`이 있거나 `write-explainer` 흐름 중일 때만, 글을 고치기 전에 기록한다. 🔴이나 🟡이 하나라도 있으면 `--outcome`은 `미해결`이다.

```
python <이 스킬 폴더>/../write-explainer/scripts/review_state.py record --state reviews/state.json --check rubric-reviewer --outcome 통과|미해결 --result "<🔴·🟡·🟢 개수>" --files <글 파일들> numbers.json <그림 폴더>
```

`review_state.py record`는 대상 파일의 해시를 함께 저장한다. 고치기 전에 기록해야 검토한 판의 해시가 남는다.

사용자에게는 아래를 보고한다.

- 검토 범위: 에이전트가 적은 그대로(읽은 파일, 연 출처, 열지 못한 출처)
- 🔴·🟡 지적: 위치 · 인용 · 문제 · 고칠 방향
- 🟢 개수, 그리고 미검토로 남은 범주와 그 이유

이 스킬은 글을 고치지 않는다. 에이전트의 원래 판정도 고쳐 쓰지 않는다. 글을 고친 작성자가 반영 내역을 검토 기록(`reviews/<날짜>.md`) 끝의 「후속 처리」에 적는다.

## 자동으로 남는 로그

`git config --global luculent.privateRepo`를 설정한 PC에서는 에이전트가 끝날 때마다 훅이 보고를 로그로 저장한다. 이 스킬을 거치지 않고 에이전트를 실행해도 저장한다. 저장 위치와 내용은 [실제 작업에서 나온 검토 보고 모으기](../../evals/README.md#실제-작업에서-나온-검토-보고-모으기)에 있다.

## 에이전트 `rubric-reviewer`가 하는 일

`agents/rubric-reviewer.md`가 에이전트에게 주는 지시다.

- 쓸 수 있는 도구: `Read`, `Glob`, `Grep`. `cold-reader`와 달리 `omitClaudeMd` 설정이 없어 CLAUDE.md를 받는다.
- 루브릭과 근거 기준을 먼저 읽는다.
- 범주 L1–L7을 모두 본다. 게시 화면 정보가 주어졌을 때만 P를 본다.
- L7(정확성·근거)은 꼼꼼히 한다.
  - 본문의 계산과 예시 값을 직접 다시 계산한다. 기호로 쓴 수량(집합 크기, 인덱스 범위)도 직접 센다.
  - 최종 값이 맞아도, 코드·수식이 매 단계 계산하는 값을 본문이 다르게 설명하면 지적한다.
  - 식이 맞아도 현실 적용 전제(모델 가정, 관절 제한, 충돌, 잡음 모델, 측정 조건)가 빠졌으면 지적한다.
  - 검토자는 주장이 실제로 말하는 방향의 증명만 요구한다. 예: 「A인 경우에만 B」는 「B이면 A」라는 한 방향 주장이다. 검토자는 「A이면 B」의 증명은 요구하지 않는다.
  - 주장 근거 표가 있으면 행마다 근거가 본문에 있는지(닫힘 · 미닫힘)를 적는다.
- L6은 출처를 실제로 열었을 때만 `verified`로 적는다.
- 대응표가 있는 설명용 비유, 자문자답, 단계 설명은 문체(L1) 문제로 지적하지 않는다.
- 고칠 방향만 쓰고, 새 사실이나 수치를 지어내지 않는다.

보고 형식: 맨 앞에 검토 범위, 지적마다 심각도 · 규칙 · 위치 · 인용 · 문제 · 고칠 방향, 범주마다 확인한 범위 한 줄(지적이 없으면 「검토 완료, 이슈 없음」, 못 봤으면 「미검토 — 이유」), 마지막에 🔴·🟡·🟢 개수.

## 확인한 것과 확인할 것

- [x] `skills/rubric-review/SKILL.md`, `agents/rubric-reviewer.md`, `review-rubric.md`, `check_numbers.py`·`review_state.py`의 머리 주석을 읽고 위 내용을 적었다.
- [ ] 이 스킬을 실제 글에 돌려 보지는 않았다. `evals/README.md`에는 이 에이전트용 보류 시험 3개(h2~h4)가 있고, 이번에 돌리지 않았다. 보류 시험은 에이전트 지시문을 쓰는 동안 열어 보지 않은 실제 사례로, 처음 보는 글에서도 에이전트가 원하는 지적을 내는지 보는 시험이다. h2~h4는 저장소 작성자의 블로그 글 세 편에서 뽑은 본문이다.
- [ ] 확인 필요 — `cold-read`는 한 편에 최대 2회로 횟수를 정했지만, 이 스킬은 횟수를 정하지 않았다. 의도인지 확인이 필요하다.
