# Luculent 사용 안내

Luculent는 Claude Code와 Codex에서 에이전트가 쓰는 모든 한국어 답변에 공통 작성 지침을 전달한다. 설치를 마치면 사용자는 평소처럼 질문하면 된다. 진행 알림, 확인 질문, 오류 설명, 최종 답변, 문서에 같은 지침이 적용된다. 사용자가 다른 언어나 출력 형식을 지정하면 에이전트는 그 요청을 따른다.

## 설치와 확인

터미널에서 `node --version`을 실행해 Node.js가 설치돼 있는지 확인한다. 다음 명령은 GitHub의 Nisaba 저장소에서 Luculent를 설치한다.

### Claude Code

Nisaba 0.5.3부터 Claude Code는 Nisaba를 설치할 때 Luculent도 설치한다. Claude Code 2.1.341에서 사용자(`user`), 프로젝트(`project`), 로컬(`local`) 범위를 각각 빈 설정으로 시험했다. 매번 Nisaba만 설치했고, 설치 목록에서 두 플러그인의 범위가 일치했다. 사용자 범위라면 다른 프로젝트의 일반 대화에도 작성 지침이 적용된다.

GitHub 마켓플레이스에서 이전 버전을 설치했다면 터미널에서 다음 명령을 실행한다.

```sh
claude plugin marketplace update nisaba
claude plugin update nisaba@nisaba
claude plugin update luculent@nisaba
claude plugin list
```

목록에서 `nisaba@nisaba`가 0.5.3 이상이고 `luculent@nisaba`가 활성화됐는지 확인한다. 이미 열려 있는 Claude 대화에서는 `/reload-plugins`를 입력한 뒤 작업을 이어간다. 로컬 폴더를 마켓플레이스로 등록했다면 먼저 그 폴더를 새 버전으로 업데이트한다. [Claude Code의 플러그인 의존성 안내](https://code.claude.com/docs/en/plugins/dependencies#bundle-plugins-for-a-team)

Luculent만 쓰려면 터미널에서 다음 명령을 실행한다.

```sh
claude plugin marketplace add XsQuare01/nisaba
claude plugin install luculent@nisaba --scope user
claude plugin list
```

사용자 범위에 설치하면 다른 프로젝트의 Claude 대화에서도 작성 지침을 받는다. 열려 있는 대화에는 `/reload-plugins`로 적용한다.

### Codex

```sh
codex plugin marketplace add XsQuare01/nisaba
codex plugin add luculent@nisaba
codex plugin list --marketplace nisaba
```

목록에 `luculent@nisaba`가 `installed, enabled`로 표시되면 Codex 대화창에서 `/hooks`를 연다. Luculent의 `SessionStart`, `UserPromptSubmit`, `SubagentStart` 세 항목을 신뢰하도록 설정한 뒤 새 세션을 연다. Codex는 사용자가 신뢰한 훅을 실행한다.

## 작성 지침 끄기

Luculent 0.3.1부터 Nisaba의 스킬을 쓰면서 작성 지침만 끌 수 있다. 이 PC의 모든 Claude Code 프로젝트에 적용하려면 `~/.claude/settings.json`에 다음 값을 추가한다. 한 프로젝트에서 본인에게만 적용하려면 그 프로젝트의 `.claude/settings.local.json`에 추가한다. 이미 `env` 항목이 있으면 그 안에 값 하나만 추가한다.

```json
{
  "env": {
    "LUCULENT_DISABLE_GUIDE": "1"
  }
}
```

설정 후 새 대화를 열면 세션 시작, 질문 입력, 하위 에이전트 시작 시 작성 지침이 전달되지 않는다. 다시 켜려면 추가한 값을 지우고 새 대화를 연다. 이미 이전 대화에 들어간 지침은 그 대화의 기록에 남는다. 공개 피드백은 여전히 사용자가 요청할 때만 전송한다.

Claude Code 2.1.341의 빈 사용자 설정에서 의존 플러그인 자체를 끄는 방법도 시험했다. Nisaba를 켠 상태에서 `claude plugin disable luculent@nisaba`를 실행하자 Claude Code가 요청을 거절했다. Luculent만 제거하는 명령은 경고와 함께 성공했지만, 다시 불러온 세션에서는 `/nisaba:cold-read`도 사라졌다. Nisaba를 계속 쓰려면 위의 `env` 설정을 사용한다.

## 일반 대화에서 작동하는 방식

세션이 시작되면 에이전트는 작성 지침 전체를 받는다. 사용자가 질문할 때마다 Luculent는 핵심 지침을 한 번 더 전달한다. 하위 에이전트도 시작할 때 지침을 받는다. 예외는 `nisaba:cold-reader`와 `luculent:guide-checker`다. `nisaba:cold-reader`는 작성자의 보고 기준을 모르는 상태에서 글을 읽고 막힌 곳을 기록한다. `luculent:guide-checker`는 `/luculent`의 판정 에이전트이고, 판정 기준 파일에 적힌 지침만 보고 판정한다. `nisaba:rubric-reviewer`는 정해진 평가 기준으로 전문가 보고서를 작성하므로 작성 지침을 받는다. [Claude Code가 훅에 전달하는 에이전트 이름](https://code.claude.com/docs/en/hooks#subagentstart)

핵심 지침에는 어떤 용어를 쓸 수 있는지, 문서에서 지적한 위치를 어떻게 표시하는지가 들어 있다. 진행 알림은 기본적으로 한국어로 쓴다. 저장소가 커밋 메시지나 코드 주석의 언어를 정했다면 에이전트는 해당 산출물을 저장소 규칙에 맞춰 쓴다.

예를 들어 사용자가 회의에서 결정한 사항을 물었는데 회의록에는 제안만 남아 있다면, 작성 지침은 에이전트에게 “운영팀이 변경을 제안했습니다”라고 쓰도록 안내한다. 에이전트가 근거 없이 승인까지 받았다고 쓰면 사용자는 같은 대화에서 바로 수정을 요청할 수 있다. [한국어 작성 지침 전문](../../plugins/luculent/writing-guide.ko.md)

## 직전 답변 교정(`/luculent`)

Luculent 0.4.0부터 Claude Code 대화창에 `/luculent`를 입력하면 Luculent가 직전 답변을 교정한다.

1. 판정 에이전트(`luculent:guide-checker`)가 직전 답변의 최종 답변을 작성 지침과 대조해, 지침을 어긴 문장을 찾고 문장마다 고친 문장을 낸다. 최종 답변은 그 답변에서 Claude가 마지막으로 보인 글 한 덩어리다.
2. 스크립트가 최종 답변에서 그 문장들만 고친 문장으로 바꿔 고친 답변을 만든다. 그 밖의 글자는 바꾸지 않는다.
3. Claude가 고친 답변을 대화창에 보이고, 고친 곳의 수와 로그 문서의 경로를 알린다.

로그 문서에는 고친 곳마다 원래 문장, 고친 문장, 어긴 지침 문장과 이유가 들어간다. 그 답변의 입력에 Luculent 훅이 지침을 보냈는지, 이 세션의 Luculent 훅 실패, 고친 답변과 원래 최종 답변 전체도 함께 들어간다. 어긴 곳이 없으면 아무것도 고치지 않고 로그 문서도 저장하지 않는다.

예를 들어 직전 답변에 「원인 1 표를 보면 됩니다.」라는 문장이 있었다면, 판정 에이전트는 답변이 지은 이름 「원인 1」을 지적하고 「저장 실패 원인을 모은 표를 보면 됩니다.」처럼 고친다. 로그 문서에는 이렇게 남는다.

```markdown
### 고친 곳 1

- 원래 문장: 「원인 1 표를 보면」
- 고친 문장: 「저장 실패 원인을 모은 표를 보면」
- 어긴 지침: 「버튼은 화면에 표시된 이름으로」 항목의 「개념, 작업, 검토 결과에 임의로 이름이나 줄임말을 붙이지 않는다」 — 답변이 지은 이름 「원인 1」을 뜻을 밝히지 않고 썼다.
```

### 부르는 방법

| 입력 | 교정하는 답변 |
| --- | --- |
| `/luculent` | 지금 세션의 직전 답변. 앞서 `/luculent`가 보인 고친 답변과 보고는 건너뛴다 |
| `/luculent <세션 기록 파일 경로>` | 그 파일의 마지막 답변. Claude Code는 세션 기록을 `~/.claude/projects/<프로젝트 폴더>/<세션 번호>.jsonl`에 저장한다 |

`/luculent:luculent`도 같은 스킬을 부른다. 다른 플러그인이 `/luculent`라는 이름의 명령을 갖고 있으면 이 긴 이름을 쓴다.

`/luculent`를 두 번 이어서 부르면 두 번째도 같은 답변을 다시 판정하고, 로그 문서를 따로 저장한다. 판정 에이전트는 매번 새로 판정하므로 결과가 다를 수 있다.

Luculent 0.x에서는 사용자가 `/luculent`를 입력할 때만 실행된다. Claude가 스스로 이 스킬을 실행하지 않는다. 판정과 고친 문장이 얼마나 맞는지 로그 문서로 확인하는 단계이기 때문이다. 부를 때마다 판정 에이전트 하나가 실행된다.

`/luculent`는 Claude Code에서만 쓸 수 있다. 지금 세션을 찾을 때 Claude Code가 스킬에 넣어 주는 세션 번호를 쓰기 때문이다. Codex에서는 시험하지 않았다. 훅과 마찬가지로 Node.js가 필요하다.

### 고친 문장을 적용하지 않는 경우

스크립트는 판정 에이전트가 낸 고침을 순서대로 적용한다. 다음 경우에는 적용하지 않고, 로그 문서의 「적용하지 않은 고침」에 이유와 함께 적는다.

| 경우 | 로그 문서에 적는 이유 |
| --- | --- |
| 원래 문장을 최종 답변에서 찾지 못함 | 답변에서 찾지 못함 |
| 원래 문장이 최종 답변에 두 번 이상 나옴 | 답변에 두 번 이상 나옴 |
| 고칠 사실을 몰라 판정 에이전트가 고친 문장을 비워 둠 | 고친 문장 없음 |
| 고친 문장이 원래 문장과 같음 | 고친 문장이 원래 문장과 같음 |
| 앞서 적용한 고침과 같은 글자를 고침 | 다른 고친 곳과 겹침 |

원래 문장을 찾을 때 공백과 줄바꿈의 차이는 무시한다. 고침을 하나도 적용하지 못하면 답변은 그대로 두고, 로그 문서만 저장한다.

### 저장 위치

로그 문서를 저장하는 폴더는 Git 설정 `luculent.privateRepo`에 따라 다르다.

| `git config --global luculent.privateRepo` | 로그 문서 폴더 |
| --- | --- |
| 설정돼 있음 | `<그 저장소>/evals/private/luculent/logs/` |
| 설정돼 있지 않음 | `~/.claude/luculent/logs/`. 환경 변수 `CLAUDE_CONFIG_DIR`을 설정했으면 그 폴더 아래 `luculent/logs/` |

파일 이름은 `<입력 날짜>-<시각>-<입력 앞부분>.md`이다. 입력은 교정한 답변의 입력(질문, 명령 등)이다. 입력 앞부분은 공백을 `-`로 바꾸고, 파일 이름에 쓸 수 없는 글자를 뺀 뒤 30자까지 쓴다. 예를 들어 2026년 12월 11일 14시 05분의 질문 「저장이 안 되는 원인을 정리해 줘」에 대한 답변을 교정하면 파일 이름은 `2026-12-11-1405-저장이-안-되는-원인을-정리해-줘.md`다. 같은 이름의 파일이 있으면 `-2`, `-3`을 붙인다. 세션 번호는 파일 이름에도 로그 문서에도 넣지 않는다.

로그 문서에는 대화 원문이 들어간다. 그래서 저장할 폴더가 Git 작업 폴더 안이면, Git이 그 경로를 무시할 때(`.gitignore`에 들어 있을 때)만 저장한다. 무시하지 않으면 저장하지 않고 이유를 알린다. 해결 방법은 저장 위치에 따라 다르다. `luculent.privateRepo`를 설정했으면 그 저장소의 `.gitignore`에 `evals/private/`를 넣거나 설정을 지운다. 설정하지 않았는데 거절되면 Claude Code 설정 폴더가 Git 작업 폴더 안에 있는 것이다. 그 저장소의 `.gitignore`에 `luculent/logs/` 폴더를 넣는다. 이 확인은 판정 에이전트를 실행하기 전에 한 번, 로그 문서를 쓰기 직전에 한 번 한다. 그래서 설정이 잘못돼 있으면 판정 비용을 쓰기 전에 멈춘다. 로그 문서를 이슈나 다른 저장소에 올리지 않는다.

판정하는 동안에는 답변, 판정 기준, 판정 결과, 고친 답변을 운영체제 임시 폴더 아래 `luculent-`로 시작하는 폴더에 둔다. `/luculent`는 고친 답변을 보인 뒤, 또는 도중에 실패하면 그 폴더를 지운다. 사용자가 실행 도중에 대화를 멈추면 폴더가 남는다. 이때는 임시 폴더에서 `luculent-`로 시작하는 폴더를 직접 지운다.

### 판정의 한계

- 판정 에이전트는 직전 답변의 입력과 최종 답변만 본다. 앞선 대화를 알아야 하는 지침(예: 사용자가 거절한 방법을 다시 제안하지 않는다)은 판정하지 못한다.
- 진행 메시지(최종 답변 앞에 보인 글)는 판정하지도 고치지도 않는다.
- 판정 에이전트도 모델이므로 판정과 고친 문장이 틀릴 수 있다. 스크립트는 원래 문장이 최종 답변에 한 번 있는지만 확인하고, 고친 문장이 지침을 지키는지는 확인하지 않는다.
- 문장을 지우거나 문단 순서를 바꾸는 교정은 하지 않는다.
- 그 답변 전에 세션에 마지막으로 전달된 지침 전체로 판정한다. 그 지침이 지금 설치된 지침과 다르면 로그 문서의 부록에 그 지침을 싣는다.

## 지침이 전달되지 않을 때

누가 실패를 알리는지는 Luculent의 훅 스크립트(`hooks/context.cjs`)가 실행됐는지에 따라 다르다.

- 훅 스크립트가 실행된 뒤 실패한 경우: Luculent가 `Luculent:`로 시작하는 알림으로 이유와 해결 방법을 알린다.
- 훅 스크립트가 실행되기 전에 실패한 경우(Node.js를 찾지 못할 때 등): Claude Code가 훅 오류로 처리한다. Luculent는 알릴 수 없다.

### `Luculent:` 알림

| 알림 문구 | 뜻 | 해결 |
| --- | --- | --- |
| `Luculent: 작성 지침 파일을 읽지 못해 지침을 보내지 못했습니다(<오류 코드>). 플러그인을 다시 설치하세요.` | 플러그인 폴더의 `writing-guide.ko.md`를 읽지 못했다. 오류 코드 `ENOENT`는 파일이 없다는 뜻이다 | 플러그인을 다시 설치한다 |
| `Luculent: 작성 지침 파일의 형식이 달라 지침을 보내지 못했습니다(형식). 플러그인을 다시 설치하세요.` | 지침 파일에 제목 다음 문단이 없다. 질문을 보낼 때만 나온다. 세션 시작과 하위 에이전트에는 지침 전체를 그대로 보낸다 | 플러그인을 다시 설치한다 |
| `Luculent: Claude Code가 보낸 훅 정보를 읽지 못해 지침을 보내지 못했습니다(<오류 이름>). Claude Code를 최신 버전으로 업데이트하세요.` | Claude Code가 훅에 보낸 JSON을 읽지 못했다 | Claude Code를 업데이트한다 |

질문을 보낼 때 실패하면 실패한 입력마다 알림이 나온다. 세션을 시작할 때의 알림은 `claude -p` 시험에서 알림으로 나오지 않았고, 대화형 화면에서 보이는지는 확인하지 않았다. 하위 에이전트를 시작할 때의 실패는 알림을 내지 않고 훅 오류로만 기록된다. `/luculent`를 실행하면 이 세션의 Luculent 훅 실패로 함께 알린다.

### Node.js가 없을 때

`node`를 찾지 못하면 훅 명령이 실패해 지침이 전달되지 않는다. 오류 문구는 훅을 실행한 셸에 따라 다르다. 아래는 2026-12-11에 Windows 11 한국어판에서 `PATH`에서 Node.js 폴더를 뺀 채 각 셸로 `node -e 1`을 직접 실행한 결과다. Claude Code가 훅을 실행했을 때 화면에 이 문구가 그대로 보이는지는 확인하지 않았다.

| 셸 | 오류 문구 | 종료 코드 |
| --- | --- | --- |
| Git Bash | `/usr/bin/bash: line 1: node: command not found` | 127 |
| Windows PowerShell 5.1 | `node : 'node' 용어가 cmdlet, 함수, 스크립트 파일 또는 실행할 수 있는 프로그램 이름으로 인식되지 않습니다.` 영어 표시: `The term 'node' is not recognized as the name of a cmdlet, function, script file, or operable program.` | 1 |
| cmd.exe | `'node'은(는) 내부 또는 외부 명령, 실행할 수 있는 프로그램, 또는 배치 파일이 아닙니다.` 영어 표시: `'node' is not recognized as an internal or external command, operable program or batch file.` | 1 |

해결 방법은 Node.js LTS 버전을 설치하고, 새 터미널에서 `node --version`이 버전 번호를 출력하는지 확인한 뒤 Claude Code를 다시 시작하는 것이다. `/luculent`도 처음에 `node --version`을 실행하고, Node.js가 없으면 이 방법을 알린 뒤 멈춘다.

`LUCULENT_DISABLE_GUIDE`를 `"1"`로 두어도 Node.js가 없으면 훅 명령은 실패한다. 이 값은 Node.js가 훅 스크립트를 실행한 뒤에 확인하기 때문이다. 훅 오류까지 없애는 방법은 설치 방법에 따라 다르다.

- Luculent만 설치했으면 `claude plugin disable luculent@nisaba`로 플러그인을 끈다.
- Nisaba와 함께 설치했으면 Claude Code가 Luculent만 끄는 요청을 거절한다(「작성 지침 끄기」). 이때는 Node.js를 설치해야 훅 오류가 없어진다.

## 피드백 보내기

| 사용자가 대화에서 하는 말 | 에이전트가 하는 일 |
| --- | --- |
| “누가 제안한 건지 밝혀서 다시 써줘.” | 대화에서 답변을 고친다. |
| “방금 지적한 내용을 Luculent에 보내면 어떻게 올라가? 초안만 보여줘.” | 공개될 제목과 본문을 대화창에 보여 준다. |
| “방금 지적한 내용을 Luculent에 피드백으로 보내줘.” | 작업 상황과 문제를 요약해 공개 이슈를 등록하고 이슈 링크를 알려 준다. |

공개 이슈에는 작업의 종류, 에이전트가 한 실수, 대화에서 확인된 결과를 담는다. 예를 들어 사용자가 현상의 원인을 물었고 에이전트의 결론에 근거가 부족했다면 다음 두 문장으로 보낼 수 있다.

> 사용자가 관찰한 현상의 원인을 물었다. 에이전트가 확인한 사실만으로 뒷받침할 수 없는 결론을 냈다.

Luculent는 대화 원문, 프로젝트명, 파일 경로, 로그를 첨부하지 않는다. 정해진 항목으로 문제를 정확하게 설명하기 어려우면 에이전트가 프로젝트 정보를 뺀 문단을 먼저 보여 준다. 사용자가 해당 문단의 공개를 승인하면 에이전트가 전송한다.

피드백을 보낼 때는 GitHub CLI(`gh`)에 로그인해야 한다. 이슈에는 로그인한 GitHub 계정이 작성자로 표시된다. [공개 이슈 목록](https://github.com/XsQuare01/nisaba/issues)

사용자가 로컬 보관을 설정한 PC에서는 공개 이슈와 별도로 지적받은 문장을 비공개 평가 예문으로 남긴다. 사용자가 원문 보관을 거절하면 저장하지 않는다. [비공개 예문과 효과 측정](../../evals/luculent.md)
