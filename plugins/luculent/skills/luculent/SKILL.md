---
name: luculent
description: 사용자가 /luculent를 입력했을 때만 실행한다. 직전 답변을 Luculent 작성 지침과 대조해 지침을 어긴 문장을 고친 답변을 보여 주고, 고친 곳마다 원래 문장, 고친 문장, 어긴 지침을 이 PC에 로그 문서로 저장한다.
argument-hint: "[세션 기록 파일 경로]"
disable-model-invocation: true
---

# Luculent 직전 답변 교정

이 스킬은 직전 답변의 최종 답변(그 답변에서 마지막으로 보인 글 한 덩어리)을 판정 에이전트에게 지침과 대조하게 한다. 판정 에이전트가 지침을 어긴 문장과 고친 문장을 내면, 스크립트가 그 문장들을 바꿔 넣어 고친 답변을 만들고 로그 문서를 저장한다. 어긴 곳이 없으면 로그 문서를 저장하지 않는다. 로그 문서와 임시 파일에는 대화 원문이 들어간다. 로그 문서의 내용을 이슈, 다른 저장소, 외부 서비스로 보내지 않는다.

아래에서 「스크립트」는 `${CLAUDE_SKILL_DIR}/scripts/luculent.cjs`다. 경로에 공백이 있을 수 있으므로 따옴표로 감싸 실행한다. 스크립트는 성공하면 표준 출력에 JSON 한 줄을 쓰고, 실패하면 표준 오류에 한국어 한 줄을 쓴다. 스크립트 명령에 `echo` 같은 다른 명령을 이어 붙이지 않는다. 실패하면 Bash 도구 결과에 종료 코드가 나온다.

이 명령에 붙은 인자: `$ARGUMENTS`

1. `node --version`을 실행한다. 실패하면 사용자에게 다음을 알리고 멈춘다.
   - Node.js를 찾지 못해 `/luculent`를 실행할 수 없다.
   - 같은 이유로 Luculent 훅도 이 PC에서 작성 지침을 보내지 못하고 있다.
   - https://nodejs.org 에서 LTS 버전을 설치하고, 새 터미널에서 `node --version`이 버전 번호를 출력하는지 확인한 뒤 Claude Code를 다시 시작한다.
2. 인자가 비어 있으면 지금 세션의 직전 답변을 준비한다.

   ```
   node "${CLAUDE_SKILL_DIR}/scripts/luculent.cjs" prepare --session "${CLAUDE_SESSION_ID}"
   ```

   인자가 있으면 `--session "${CLAUDE_SESSION_ID}"` 대신 `--file "<인자로 받은 경로>"`를 쓴다. 그 세션 기록의 마지막 답변을 교정한다.
   - 종료 코드 3: 이 명령은 Claude Code 세션에서만 쓸 수 있다고 알리고 멈춘다.
   - 종료 코드 4: 로그 문서를 저장할 수 없어 판정 전에 멈춘 것이다. 작업 폴더는 만들어지지 않았다. 표준 오류의 문구를 전하고, 4번에 적은 종료 코드 4의 해결 방법을 알린다.
   - 다른 실패: 표준 오류의 문구를 그대로 전하고 멈춘다.
   - 성공: 출력은 `{"workdir", "answer", "criteria", "result", "hookFailures", "noLuculentRecords"}` 모양이다. `workdir`가 `null`이면 교정할 답변이 없다고 알리고, 5번의 `hookFailures` · `noLuculentRecords` 안내만 한 뒤 끝낸다.
3. Agent 도구를 `subagent_type: "nisaba:guide-checker"`로 하나 실행한다. 프롬프트에는 두 줄만 쓴다.

   ```
   답변: <answer 경로>
   판정 기준: <criteria 경로>
   ```

   에이전트가 돌려준 글을 고치지 않고 그대로 Write 도구로 `result` 경로에 저장한다.
4. 스크립트로 고침을 적용한다: `node "<스크립트>" finish --workdir "<workdir>"`.
   - 종료 코드 2: 판정 결과를 읽지 못한 것이다. 판정 에이전트를 한 번 다시 실행하고, 결과를 `result` 경로에 다시 저장한 뒤 `finish`를 다시 실행한다.
   - 다시 실패했거나 종료 코드가 2가 아닌 실패: `node "<스크립트>" cleanup --workdir "<workdir>"`로 작업 폴더를 지우고, 표준 오류의 문구를 전하고 멈춘다. 종료 코드 4는 로그 문서를 저장하지 않았다는 뜻이다. 문구가 Git이 경로를 무시하지 않는다고 하면, 문구에 든 경로에 따라 다르게 알린다.
     - 경로가 `evals/private/luculent/logs`로 끝나면: `git config --global luculent.privateRepo`가 가리키는 저장소의 `.gitignore`에 `evals/private/`를 넣거나 그 설정을 지우면 된다. 설정을 지우면 로그 문서는 Claude Code 설정 폴더의 `luculent/logs/`에 저장된다.
     - 그 밖의 경로면: 기본 저장 위치인 Claude Code 설정 폴더의 `luculent/logs/`가 Git 작업 폴더 안에 있는 것이다(예: 설정 폴더를 Git으로 관리하는 경우). 그 저장소의 `.gitignore`에 이 폴더를 넣으면 된다.
5. `finish`의 출력은 `{"log", "corrected", "fixes", "skipped", "hookFailures", "noLuculentRecords"}` 모양이다. `fixes`는 고친 곳의 수, `skipped`는 판정 에이전트가 냈지만 적용하지 않은 고침의 수다. 경우에 따라 다르게 알린다.
   - `corrected`가 있으면: `corrected` 파일을 Read로 연 뒤 `node "<스크립트>" cleanup --workdir "<workdir>"`로 작업 폴더를 지운다. 사용자에게 「직전 답변에서 지침을 어긴 <fixes>곳을 고친 답변입니다.」 한 줄을 쓰고, 이어서 파일 내용을 글자 그대로 보인다. 줄이거나, 더 고치거나, 설명을 섞지 않는다. 그 뒤에 `skipped`가 0이 아니면 적용하지 않은 고침의 수를, 마지막으로 로그 문서의 전체 경로를 알린다.
   - `corrected`가 `null`이고 `log`가 있으면: 판정 에이전트가 낸 고침을 하나도 적용하지 못해 답변을 그대로 두었다고 알린다. 적용하지 않은 고침의 수와 로그 문서의 전체 경로를 알린다. 이유는 로그 문서에 있다.
   - `log`가 `null`이면: 직전 답변에서 지침을 어긴 곳을 찾지 못했다고 알린다. 로그 문서는 저장하지 않았다.
   - `noLuculentRecords`가 `true`이면 이 세션에는 Luculent 지침 전달 기록이 없다고 알린다. 지침을 끈 경우(`LUCULENT_DISABLE_GUIDE=1`), 플러그인이 꺼진 경우, Luculent를 설치하기 전의 세션이 여기에 든다.
   - `hookFailures`가 있으면 오류 문구와 횟수를 전하고 뜻과 해결 방법을 설명한다. `Luculent:`로 시작하는 문구에는 이유와 해결 방법이 들어 있다. Git Bash의 `command not found`와 종료 코드 127, Windows PowerShell의 `'node' 용어가 … 인식되지 않습니다`(영어 표시 `The term 'node' is not recognized`), cmd.exe의 `'node'은(는) 내부 또는 외부 명령 … 이 아닙니다`(영어 표시 `'node' is not recognized as an internal or external command`)는 모두 훅을 실행한 셸이 `node`를 찾지 못했다는 뜻이다(1번의 설치 방법). `ENOENT`는 작성 지침 파일이 없다는 뜻이므로 플러그인을 다시 설치한다. 그 밖의 문구는 원인을 단정하지 말고 문구를 그대로 보여 준다. 이 세션 도중에 Node를 설치했거나 다른 PC의 세션 기록을 인자로 줬다면, 1번을 통과했어도 기록에 훅 실패가 남아 있을 수 있다.
   - 고친 답변 말고는 경로와 숫자만 쓴다. 로그 문서의 원래 문장, 고친 문장, 이유를 보고에 옮기지 않는다.
