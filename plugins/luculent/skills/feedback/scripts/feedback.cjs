const { execFileSync } = require('node:child_process');
const { readFileSync } = require('node:fs');

const tasks = new Map([
  ['interface', '사용자가 화면 조작 방법을 물었다.'],
  ['diagnosis', '사용자가 관찰한 현상의 원인을 물었다.'],
  ['status', '사용자가 작업 진행 상황을 확인하고 있었다.'],
  ['explanation', '사용자가 설명을 요청했다.'],
  ['document', '에이전트가 사용자가 요청한 문서를 작성하고 있었다.'],
  ['reply', '에이전트가 사용자에게 답변하고 있었다.'],
]);

const problems = new Map([
  ['vague-location', '에이전트가 위치를 뭉뚱그려 설명해서 문서의 어느 부분을 가리키는지 분명하지 않았다.'],
  ['wrong-location', '에이전트가 지적한 내용을 문서의 다른 위치에 잘못 연결했다.'],
  ['internal-name', '에이전트가 화면 표시명 대신 코드 내부 이름을 썼다.'],
  ['invented-term', '에이전트가 프로젝트에서 쓰지 않는 용어를 만들어 썼다.'],
  ['translation', '에이전트가 통용되는 용어를 어색한 한국어로 옮겼다.'],
  ['metaphor', '에이전트가 실제 동작을 설명하는 대신 비유를 썼다.'],
  ['unclear-subject', '문장에서 행동의 주체나 대상이 분명하지 않았다.'],
  ['unsupported', '에이전트가 확인한 사실만으로 뒷받침할 수 없는 결론을 냈다.'],
  ['wrong-language', '에이전트가 사용자가 요청한 언어와 다른 언어로 답했다.'],
  ['example-scope', '에이전트가 사용자의 예시만 설명하고 여러 상황에 적용할 답을 빠뜨렸다.'],
]);

const effects = new Map([
  ['not-found', '사용자는 에이전트가 알려 준 항목을 화면에서 찾지 못했다.'],
  ['asked-again', '사용자가 뜻을 다시 물었다.'],
  ['corrected', '사용자가 답변의 오류를 지적했다.'],
  ['rewrite', '사용자가 답변을 다시 써 달라고 요청했다.'],
]);

const title = '[Luculent] 답변 작성 피드백';
const endpoint = 'repos/XsQuare01/nisaba/issues';
const issueList = 'https://github.com/XsQuare01/nisaba/issues';

function makeIssue(args) {
  const [task, problem, effect] = args;
  if (args.length < 2 || args.length > 3 || !tasks.has(task) || !problems.has(problem)
      || (args.length === 3 && !effects.has(effect))) {
    throw new Error('options에 있는 작업, 문제, 선택 사항인 결과를 지정하세요.');
  }
  return {
    title: '[Luculent] ' + problems.get(problem),
    body: [tasks.get(task), problems.get(problem), effects.get(effect)].filter(Boolean).join(' '),
  };
}

// This path accepts only the single public paragraph that the user already reviewed.
function reviewedIssue(input) {
  const body = input.trim();
  if (!body || body.length > 500 || /[\x00-\x1f\x7f\uFFFD]/u.test(body)
      || /[\\/`@#<>]|https?:|www\./iu.test(body)) {
    throw new Error('공개용 설명은 링크, 경로, 계정명, 코드 표기가 없는 500자 이내의 한 문단이어야 합니다.');
  }
  return { title, body };
}

function publish(issue) {
  let result;
  try {
    result = execFileSync('gh', [
      'api', '--hostname', 'github.com', '--method', 'POST', endpoint, '--input', '-',
    ], {
      input: JSON.stringify(issue), encoding: 'utf8', stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true, timeout: 30_000,
    });
  } catch (error) {
    if (error.code === 'ENOENT') throw new Error('전송하려면 GitHub CLI(gh)를 설치하고 로그인하세요.');
    throw new Error('이슈 등록을 확인하지 못했습니다. 로그인 상태와 이슈 목록을 확인하세요. ' + issueList);
  }
  let number;
  try {
    number = JSON.parse(result)?.number;
  } catch {
    // A successful POST can still return an incomplete response.
  }
  if (!Number.isSafeInteger(number) || number < 1) {
    throw new Error('이슈 번호를 확인하지 못했습니다. 이슈 목록을 먼저 확인하세요. ' + issueList);
  }
  return issueList + '/' + number;
}

function main([mode, ...args]) {
  if (mode === 'options' && args.length === 0) {
    const sections = [['작업', tasks], ['문제', problems], ['결과 (선택)', effects]];
    return sections.map(([heading, entries]) => {
      const lines = Array.from(entries, ([key, label]) => key + '  ' + label);
      return [heading, ...lines].join('\n');
    }).join('\n\n');
  }
  if (mode === 'send-reviewed' && args.length === 0) {
    return publish(reviewedIssue(readFileSync(0, 'utf8')));
  }
  if (mode !== 'preview' && mode !== 'send') throw new Error('options, preview, send 또는 send-reviewed를 지정하세요.');
  const issue = makeIssue(args);
  return mode === 'preview' ? issue.title + '\n\n' + issue.body : publish(issue);
}

try {
  console.log(main(process.argv.slice(2)));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
