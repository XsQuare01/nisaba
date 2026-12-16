# 스킬별 설명

이 폴더에는 Nisaba의 문서 작성·검토 스킬 5개와 Luculent의 사용 안내가 있다. [Luculent 사용 안내](luculent.md)에서 Claude Code와 Codex 설치 방법, 일반 대화에 작성 지침이 적용되는 시점, 공개 피드백 전송 방법을 확인할 수 있다.

- Nisaba 스킬 문서 작성 기준은 2026-12-08의 `main` 커밋 `73c4de2`(Nisaba v0.5.1)이다.
- 독자 검토 결과를 사용자에게 전달하는 방법은 [Nisaba v0.5.2의 보고 지침](cold-read.md#5-보고하기)에 맞춰 갱신했다.

## 낱말

이 폴더의 모든 문서가 아래 낱말을 이 뜻으로 쓴다. 스킬마다 따로 쓰는 낱말은 각 문서의 「낱말」 절에 있다.

- **스킬:** `skills/<이름>/SKILL.md` 파일 하나와 같은 폴더의 참고 문서·스크립트를 합친 것. Claude는 평소에 SKILL.md 맨 위의 `description`(한두 문장 설명)만 알고 있다. 사용자의 요청이 그 설명과 맞으면 Claude가 본문을 읽고 그대로 따른다. 사용자가 `/nisaba:<이름>`을 입력해 직접 부를 수도 있다.
- **에이전트:** `agents/<이름>.md`에 정의된 서브에이전트. 메인 Claude가 `Agent` 도구로 일을 맡기면, 별도의 Claude가 그 파일의 지시와 넘겨받은 프롬프트만 가지고 일한 뒤 보고를 돌려준다. 메인 대화의 내용은 받지 않는다.
- **스크립트:** 스킬 폴더의 `scripts/`에 든 프로그램. Claude가 셸에서 `python`·`node`·`powershell`로 실행하고, 출력과 종료 코드를 읽어 다음 일을 정한다.
- **작성자:** 스킬을 따라 글을 쓰고 고치는 쪽. 보통은 스킬을 불러온 메인 Claude이고, 사용자가 직접 고치면 사용자다. 원본 문서를 만든 사람은 「원본을 만든 사람」으로 따로 쓴다.
- **저장소 작성자:** nisaba 저장소와 플러그인을 만든 사람. 문서 끝의 「확인 필요」 항목은 저장소 작성자가 정할 것이다.
- **플러그인:** 함께 설치할 기능을 모은 패키지. 문서 작성·검토 스킬의 이름은 `nisaba:`로 시작한다. Claude Code에서는 Luculent의 스킬도 Nisaba 플러그인에 들어 있어 `nisaba:feedback`, `nisaba:luculent`처럼 `nisaba:`로 시작한다.

## 문서 목록

Nisaba의 검토 에이전트 `cold-reader`와 `rubric-reviewer`는 해당 에이전트를 부르는 스킬 문서에서 설명한다.

| 문서 | 스킬 | 하는 일 | 부르는 에이전트 | 실행하는 스크립트 |
| --- | --- | --- | --- | --- |
| [write-explainer.md](write-explainer.md) | `nisaba:write-explainer` | 수학·공학 해설 글과 기능 개발기를 8단계로 쓴다 | `cold-reader`, `rubric-reviewer` | `check_numbers.py`, `check_terms.py`, `check_style.py`, `list_questions.py`, `check_quotes.py`, `review_state.py` |
| [cold-read.md](cold-read.md) | `nisaba:cold-read` | 독자 검토만 따로 돌린다 | `cold-reader` | `check_quotes.py`, `review_state.py` |
| [rubric-review.md](rubric-review.md) | `nisaba:rubric-review` | 전문가 검토만 따로 돌린다 | `rubric-reviewer` | `check_numbers.py`, `review_state.py` |
| [write-docs-manual.md](write-docs-manual.md) | `nisaba:write-docs-manual` | Word판 절차 메뉴얼을 쓴다 | 스스로 부르지 않는다. 사용자가 요청하면 `cold-read` 스킬을 거쳐 `cold-reader`가 읽는다 | `build_docx.py`, `patch_docx_chapters.py`, `update_docx.ps1`, `compose.cjs` |
| [write-notion-manual.md](write-notion-manual.md) | `nisaba:write-notion-manual` | 노션판 절차 메뉴얼을 쓴다 | 없음 | 없음. 노션에는 Claude에 연결된 노션 도구로 쓴다 |
| [Luculent](luculent.md) | `nisaba:feedback` | 사용자가 요청하면 공개할 피드백 초안을 보여 주거나 GitHub 이슈로 보낸다 | 없음 | `feedback.cjs` |

## 스킬끼리의 관계

- `cold-read`와 `rubric-review`는 `write-explainer`의 4단계(독자 검토)와 5단계(전문가 검토)만 따로 돌리는 스킬이다. 두 스킬은 자기 폴더에 스크립트가 없다. `../write-explainer/scripts/`의 스크립트를 실행한다.
- 에이전트는 `/` 목록에 뜨지 않는다(README). 그래서 사용자가 에이전트를 직접 부를 수 있게 `cold-read`·`rubric-review`를 만들었다. README는 이 두 스킬을 「입구 스킬」이라 부른다.
- `write-notion-manual`은 노션 기능에 관한 규칙만 가진다. 문장·표기·경고·그림·안전 규칙은 `../write-docs-manual/references/`를 읽는다.
- `write-docs-manual`은 HTML 목업을 Word로 옮긴 뒤 「노션판도 고칠까요?」라고 묻는다. 사용자가 원하면 `write-notion-manual`이 바뀐 장만 노션에 옮긴다.

## 저장소 전체에서 확인한 것

- [x] 단위 테스트: 저장소 맨 위에서 `python -m unittest discover -s tests`를 돌렸다(2026-12-08). 모두 99개를 실행했고, 98개 통과, 1개 건너뜀, 실패 0개다. 건너뛴 시험은 `test_docs_manual_compose`의 그림 그리기 시험이고, 확인한 PC에 Playwright가 없어서다.
- [ ] README의 시험 개수가 실제와 다르다. README는 「96개」, 실제로 실행한 시험은 99개(건너뛴 1개 포함)다. README를 고칠지 확인 필요.
- [ ] Python 버전 표기가 두 곳에서 다르다. README는 「Python 3.10 이상」, `skills/write-docs-manual/scripts/README.md`는 「Python 3.9+」다. 어느 쪽이 맞는지 확인 필요.
- [ ] 실제 글이나 메뉴얼 한 편으로 스킬을 처음부터 끝까지 돌려 보지는 않았다. 이 폴더의 문서는 SKILL.md, 에이전트 정의, 스크립트의 머리 주석과 인자 정의를 읽고 쓴 것이다.
