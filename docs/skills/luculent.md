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

세션이 시작되면 에이전트는 작성 지침 전체를 받는다. 사용자가 질문할 때마다 Luculent는 핵심 지침을 한 번 더 전달한다. 하위 에이전트도 시작할 때 지침을 받는다. 예외는 `nisaba:cold-reader`다. 이 독자는 작성자의 보고 기준을 모르는 상태에서 글을 읽고 막힌 곳을 기록한다. `nisaba:rubric-reviewer`는 정해진 평가 기준으로 전문가 보고서를 작성하므로 작성 지침을 받는다. [Claude Code가 훅에 전달하는 에이전트 이름](https://code.claude.com/docs/en/hooks#subagentstart)

핵심 지침에는 어떤 용어를 쓸 수 있는지, 문서에서 지적한 위치를 어떻게 표시하는지가 들어 있다. 진행 알림은 기본적으로 한국어로 쓴다. 저장소가 커밋 메시지나 코드 주석의 언어를 정했다면 에이전트는 해당 산출물을 저장소 규칙에 맞춰 쓴다.

예를 들어 사용자가 회의에서 결정한 사항을 물었는데 회의록에는 제안만 남아 있다면, 작성 지침은 에이전트에게 “운영팀이 변경을 제안했습니다”라고 쓰도록 안내한다. 에이전트가 근거 없이 승인까지 받았다고 쓰면 사용자는 같은 대화에서 바로 수정을 요청할 수 있다. [한국어 작성 지침 전문](../../plugins/luculent/writing-guide.ko.md)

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
