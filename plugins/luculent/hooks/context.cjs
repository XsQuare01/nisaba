const { readFileSync } = require('node:fs');
const { join } = require('node:path');

// Turning the guide off wins over every failure below, so check it before reading anything.
if (process.env.LUCULENT_DISABLE_GUIDE === '1') return;

// A first-time reader and the guide checker judge text without the author's writing instructions.
// luculent:guide-checker is the checker's name before 0.6.0; a session can still run the old plugin.
const SILENT_AGENTS = new Set(['nisaba:cold-reader', 'nisaba:guide-checker', 'luculent:guide-checker']);

const codeOf = (error) => error.code ?? error.name ?? 'Error';
const notify = (message) => process.stdout.write(JSON.stringify({ systemMessage: `Luculent: ${message}` }));

let input;
try {
  input = JSON.parse(readFileSync(0, 'utf8'));
} catch (error) {
  // Without the input there is no event name, so use the notice every hook event accepts.
  notify(`Claude Code가 보낸 훅 정보를 읽지 못해 지침을 보내지 못했습니다(${codeOf(error)}). Claude Code를 최신 버전으로 업데이트하세요.`);
  return;
}
const { hook_event_name: event, agent_type: agentType } = input;
if (SILENT_AGENTS.has(agentType)) return;

let guide;
let firstParagraph;
let failure;
try {
  guide = readFileSync(join(__dirname, '..', 'writing-guide.ko.md'), 'utf8').trim();
  // The opening paragraph is also the short reminder for later user turns.
  firstParagraph = guide.split(/\r?\n\s*\r?\n/)[1];
  // Only the reminder needs it; the other events still send the full guide.
  if (!firstParagraph && event === 'UserPromptSubmit') failure = { what: '작성 지침 파일의 형식이 달라', code: '형식' };
} catch (error) {
  failure = { what: '작성 지침 파일을 읽지 못해', code: codeOf(error) };
}

if (failure) {
  if (event === 'SubagentStart') {
    // Claude Code records this exit as a non-blocking hook error, which /luculent counts.
    process.stderr.write(`Luculent: ${failure.what} 하위 에이전트에 지침을 보내지 못했습니다(${failure.code}). 플러그인을 다시 설치하세요.\n`);
    process.exitCode = 1;
  } else {
    notify(`${failure.what} 지침을 보내지 못했습니다(${failure.code}). 플러그인을 다시 설치하세요.`);
  }
  return;
}

const context = event === 'UserPromptSubmit' ? firstParagraph : guide;
process.stdout.write(JSON.stringify({
  hookSpecificOutput: { hookEventName: event, additionalContext: context },
}));
