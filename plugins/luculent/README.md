# Luculent v0.6.3

Claude Code와 Codex에서 사용자가 읽는 모든 답변에 [공통 작성 지침](writing-guide.ko.md)을 전달한다. Claude Code에서는 Nisaba 플러그인에 들어 있고, Codex에서는 이 폴더가 Luculent 플러그인이다. 사용자는 평소처럼 질문하면 된다. 에이전트는 첫 진행 알림부터 확인 질문, 오류 설명, 최종 답변과 문서까지 같은 기준으로 쓴다. 사용자가 다른 언어나 특정 형식을 요청하면 해당 요청을 따른다.

## 로컬 저장소에서 사용하기

GitHub에서 바로 설치하는 명령과 설치 상태를 확인하는 방법은 [Luculent 사용 안내](../../docs/skills/luculent.md#설치와-확인)에 있다.

Node.js가 설치되어 있고 터미널에서 `node`를 실행할 수 있어야 한다. 아래 명령은 Nisaba 저장소 최상위 폴더에서 실행한다.

**Claude Code**에서는 Luculent가 Nisaba 플러그인에 들어 있으므로 저장소 최상위 폴더를 Nisaba로 불러온다. 한 세션 동안 바로 사용하려면 다음 명령으로 시작한다.

```sh
claude --plugin-dir .
```

로컬 저장소를 마켓플레이스로 등록해 사용자 범위에 설치하려면 다음 명령을 실행한다. 열려 있는 대화에는 `/reload-plugins`로 적용한다.

```sh
claude plugin marketplace add ./.
claude plugin install nisaba@nisaba --scope user
```

**Codex**에서는 로컬 저장소를 마켓플레이스로 등록하고 플러그인을 설치한다.

```sh
codex plugin marketplace add .
codex plugin add luculent@nisaba
```

Codex에서 `/hooks`를 열고 `luculent`의 `SessionStart`, `UserPromptSubmit`, `SubagentStart`를 확인해 신뢰한 뒤 새 세션을 연다. Codex는 아직 신뢰하지 않은 훅을 건너뛴다. [Codex 훅 문서](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks)

## 지침을 전달하는 시점

| 시점 | 모델이 받는 내용 |
| --- | --- |
| 세션 시작·재개·초기화 또는 대화 압축 후 | 공통 작성 지침 전문 |
| 사용자가 질문을 보낼 때마다 | 같은 파일의 첫 문단. 이번 답변의 모든 사용자용 문장에 적용할 기준 |
| 하위 에이전트 시작 | 공통 작성 지침 전문. 글을 처음 읽는 `nisaba:cold-reader`와 `/luculent`의 판정 에이전트 `nisaba:guide-checker`에게는 전달하지 않는다. |

Claude Code에서 Nisaba를 사용자 범위에 설치하면 Luculent 작성 지침이 다른 프로젝트의 일반 대화에도 적용된다. [Nisaba를 계속 쓰면서 작성 지침만 끄는 방법](../../docs/skills/luculent.md#작성-지침-끄기)

에이전트는 답변을 생성하기 전에 지침을 받는다. 개별 문장의 품질은 모델과 작업에 따라 달라질 수 있다. [Claude Code 훅 문서](https://code.claude.com/docs/en/hooks) · [Codex 훅 문서](https://learn.chatgpt.com/docs/hooks)

## 직전 답변 교정

Claude Code 대화창에 `/luculent`를 입력하면, 판정 에이전트가 직전 답변에서 작성 지침을 어긴 문장을 찾아 고치고, Claude가 고친 답변을 보인다. 고친 곳마다 원래 문장, 고친 문장, 어긴 지침은 이 PC에 로그 문서로 저장된다. 어긴 곳이 없으면 고치지 않고 로그 문서도 저장하지 않는다. 대화에서 「이제부터 답변마다 /nisaba:luculent 써 줘」처럼 명령 이름을 앞뒤에 공백을 두고 적어 요청하면, Claude가 답변을 보이기 전에 초안을 이렇게 검사하고 고친 답변만 보인다. 로그 문서에는 대화 원문이 들어가므로 다른 곳에 올리지 않는다. 저장 위치, 판정의 한계, 지침이 전달되지 않을 때의 오류 문구와 해결 방법은 [Luculent 사용 안내](../../docs/skills/luculent.md#직전-답변-교정luculent)에 있다.

## 답변에 대한 피드백 보내기

답변을 고치고 싶으면 평소처럼 지적하면 된다. **“방금 지적한 내용을 Luculent에 피드백으로 보내줘”**라고 요청하면 에이전트가 [Luculent의 공개 이슈 목록](https://github.com/XsQuare01/nisaba/issues)에 피드백을 등록하고 링크를 알려 준다. 전송하려면 GitHub CLI(`gh`)에 로그인한 계정이 필요하다. 이 계정이 이슈 작성자로 표시된다.

에이전트는 먼저 작업의 종류, 답변에서 생긴 문제, 대화에서 확인한 결과에 해당하는 항목을 고른다. 플러그인은 선택한 항목으로 공개 문장을 만든다. 예를 들어 “사용자가 화면 조작 방법을 물었다. 에이전트가 화면 표시명 대신 코드 내부 이름을 썼다. 사용자는 에이전트가 알려 준 항목을 화면에서 찾지 못했다.”라고 보낸다. 실제 질문, 버튼명, 코드, 로그는 보내지 않는다.

기존 항목으로 문제를 정확히 설명하기 어려우면 에이전트가 프로젝트 정보를 뺀 설명을 대화창에 먼저 보여 준다. 사용자가 그 문장을 공개해도 된다고 답하면 에이전트가 전송한다. “어떻게 올라가는지 보여줘”라고만 하면 초안만 확인할 수 있다.

비공개 예문 보관을 설정한 PC에서는 이슈 등록 후 지적받은 원문과 사용자의 지적을 로컬에 따로 보관할 수 있다. [설정과 평가 방법](../../evals/luculent.md)
