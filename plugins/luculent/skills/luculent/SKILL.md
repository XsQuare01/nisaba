---
name: luculent
description: 사용자가 /luculent를 입력했을 때만 실행한다. Claude Code 세션 기록에서 답변마다 Luculent 지침이 전달됐는지와 최종 답변이 지침을 어겼는지 점검해 이 PC에 로그 문서로 저장한다.
argument-hint: "[세션 기록 파일 경로]"
disable-model-invocation: true
---

# Luculent 답변별 지침 점검 로그

이 스킬은 Claude Code 세션 기록을 읽어 답변마다 지침 전달 기록, 실행한 스킬과 에이전트, 언어, 지침을 어긴 곳을 로그 문서로 쓴다. 로그 문서와 임시 파일에는 대화 원문이 들어간다. 대화 원문을 사용자에게 하는 보고, 이슈, 다른 저장소, 외부 서비스로 보내지 않는다.

아래에서 「스크립트」는 `${CLAUDE_PLUGIN_ROOT}/skills/luculent/scripts/luculent.cjs`다. 경로에 공백이 있을 수 있으므로 따옴표로 감싸 실행한다. 스크립트는 성공하면 표준 출력에 JSON 한 줄을 쓰고, 실패하면 표준 오류에 한국어 한 줄을 쓴다. 스크립트 명령에 `echo` 같은 다른 명령을 이어 붙이지 않는다. 실패하면 Bash 도구 결과에 종료 코드가 나온다.

이 명령에 붙은 인자: `$ARGUMENTS`

1. `node --version`을 실행한다. 실패하면 사용자에게 다음을 알리고 멈춘다.
   - Node.js를 찾지 못해 `/luculent`를 실행할 수 없다.
   - 같은 이유로 Luculent 훅도 이 PC에서 작성 지침을 보내지 못하고 있다.
   - https://nodejs.org 에서 LTS 버전을 설치하고, 새 터미널에서 `node --version`이 버전 번호를 출력하는지 확인한 뒤 Claude Code를 다시 시작한다.
2. 인자가 비어 있으면 지금 세션을 준비한다.

   ```
   node "${CLAUDE_PLUGIN_ROOT}/skills/luculent/scripts/luculent.cjs" prepare --session "${CLAUDE_SESSION_ID}"
   ```

   인자가 있으면 `--session "${CLAUDE_SESSION_ID}"` 대신 `--file "<인자로 받은 경로>"`를 쓴다. 종료 코드가 3이면 이 명령은 Claude Code 세션에서만 쓸 수 있다고 알리고 멈춘다. 종료 코드가 4이면 로그 문서를 저장할 수 없어 판정 전에 멈춘 것이다. 작업 폴더는 만들어지지 않았다. 표준 오류의 문구를 전하고, 4번에 적은 종료 코드 4의 해결 방법을 알린다. 다른 실패면 표준 오류의 문구를 그대로 전하고 멈춘다. 성공하면 출력은 `{"workdir": "<작업 폴더>", "answers": <답변 수>, "batches": [{"batch": "<묶음 파일>", "criteria": "<판정 기준 파일>", "result": "<판정 결과 파일>"}]}` 모양이다.
3. `batches`가 비어 있으면 4번으로 간다. 아니면 묶음마다 Agent 도구를 `subagent_type: "luculent:guide-checker"`로 하나씩 실행한다. 모든 묶음을 한 메시지에서 동시에 실행한다. 프롬프트에는 두 줄만 쓴다.

   ```
   답변 묶음: <batch 경로>
   판정 기준: <criteria 경로>
   ```

   각 에이전트가 돌려준 글을 고치지 않고 그대로 Write 도구로 그 묶음의 `result` 경로에 저장한다.
4. 스크립트로 로그 문서를 쓴다: `node "<스크립트>" finish --workdir "<workdir>"`.
   - 종료 코드 2: 표준 오류가 가리키는 묶음(`판정 결과 <k>번`)만 판정 에이전트를 한 번 다시 실행하고, 결과를 저장한 뒤 `finish`를 다시 실행한다.
   - 다시 실패했거나 종료 코드가 2가 아닌 실패: `node "<스크립트>" cleanup --workdir "<workdir>"`로 임시 폴더를 지우고, 표준 오류의 문구를 전하고 멈춘다. 종료 코드 4는 로그 문서를 저장하지 않았다는 뜻이다. 문구가 Git이 경로를 무시하지 않는다고 하면, 문구에 든 경로에 따라 다르게 알린다.
     - 경로가 `evals/private/luculent/logs`로 끝나면: `git config --global luculent.privateRepo`가 가리키는 저장소의 `.gitignore`에 `evals/private/`를 넣거나 그 설정을 지우면 된다. 설정을 지우면 로그 문서는 Claude Code 설정 폴더의 `luculent/logs/`에 저장된다.
     - 그 밖의 경로면: 기본 저장 위치인 Claude Code 설정 폴더의 `luculent/logs/`가 Git 작업 폴더 안에 있는 것이다(예: 설정 폴더를 Git으로 관리하는 경우). 그 저장소의 `.gitignore`에 이 폴더를 넣으면 된다.
5. `finish`의 출력은 `{"log", "answers", "violations", "notFound", "unjudged", "finalLanguages", "hookFailures", "noLuculentRecords"}` 모양이다. 사용자에게 다음을 알린다.
   - 로그 문서의 전체 경로, 답변 수, 지침을 어긴 곳의 수, 판정 에이전트가 낸 문장 가운데 답변에서 찾지 못한 것의 수, 최종 답변 언어(한국어·영어·분류 안 됨 각각의 수). `unjudged`가 0이 아니면 판정 결과가 없는 답변 수도 알린다.
   - `noLuculentRecords`가 `true`이면 이 세션에는 Luculent 지침 전달 기록이 없다고 알린다. 지침을 끈 경우(`LUCULENT_DISABLE_GUIDE=1`), 플러그인이 꺼진 경우, Luculent를 설치하기 전의 세션이 여기에 든다.
   - `hookFailures`가 있으면 오류 문구와 횟수를 전하고 뜻과 해결 방법을 설명한다. `Luculent:`로 시작하는 문구에는 이유와 해결 방법이 들어 있다. Git Bash의 `command not found`와 종료 코드 127, Windows PowerShell의 `'node' 용어가 … 인식되지 않습니다`(영어 표시 `The term 'node' is not recognized`), cmd.exe의 `'node'은(는) 내부 또는 외부 명령 … 이 아닙니다`(영어 표시 `'node' is not recognized as an internal or external command`)는 모두 훅을 실행한 셸이 `node`를 찾지 못했다는 뜻이다(1번의 설치 방법). `ENOENT`는 작성 지침 파일이 없다는 뜻이므로 플러그인을 다시 설치한다. 그 밖의 문구는 원인을 단정하지 말고 문구를 그대로 보여 준다. 이 세션 도중에 Node를 설치했거나 다른 PC의 세션 기록을 인자로 줬다면, 1번을 통과했어도 기록에 훅 실패가 남아 있을 수 있다.
   - 보고에는 경로와 숫자만 쓴다. 로그 문서의 대화 원문을 보고에 옮기지 않고, 로그 문서를 다른 곳으로 보내지 않는다.
