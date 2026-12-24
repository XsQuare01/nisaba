// Saves what nisaba:cold-reader and nisaba:rubric-reviewer reported, whichever skill ran them.
// Runs as the SubagentStop hook. `--past-sessions` saves the runs still in Claude Code's session files.
// The log holds conversation text, so it is saved only when the user set luculent.privateRepo.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const store = require('../plugins/luculent/skills/luculent/scripts/lib/store.cjs');

const AGENTS = new Set(['nisaba:cold-reader', 'nisaba:rubric-reviewer']);
const DIR_PARTS = ['nisaba', 'reviews'];

function rows(file) {
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch {
    return [];
  }
  return text.split('\n').flatMap((line) => {
    try {
      return line ? [JSON.parse(line)] : [];
    } catch {
      return []; // The last line can still be half written.
    }
  });
}

const blocks = (row) => (Array.isArray(row.message?.content) ? row.message.content : []);

function plainText(content) {
  const parts = typeof content === 'string' ? [{ type: 'text', text: content }] : content ?? [];
  return parts.map((part) => (part.type === 'text' ? part.text : `[${part.type}]`)).join('\n')
    .replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, '')
    .replace(/^ *\d+\t/gm, '')
    .trimEnd();
}

const plainMeta = (row) => (typeof row.message?.content === 'string' ? row.message.content : '');

function scan(transcript) {
  const run = { requests: [], handsOver: false, handed: [], last: '', reads: [], at: null, cwd: '' };
  const reads = new Map();
  for (const row of rows(transcript)) {
    run.at ??= row.timestamp ?? null;
    run.cwd ||= row.cwd ?? '';
    // Claude Code tells the agent this way that its report goes through the SubagentHandback tool.
    if (row.isMeta && plainMeta(row).includes('SubagentHandback(')) run.handsOver = true;
    if (row.type === 'user' && !row.isMeta && typeof row.message?.content === 'string') run.requests.push(row.message.content);
    for (const block of blocks(row)) {
      if (row.type === 'assistant' && block.type === 'text' && block.text.trim()) run.last = block.text;
      if (block.type === 'tool_use' && block.name === 'SubagentHandback') run.handed.push(block.input?.message ?? '');
      if (block.type === 'tool_use' && block.name === 'Read') {
        const read = { file: block.input?.file_path ?? '', text: '', failed: false };
        reads.set(block.id, read);
        run.reads.push(read);
      }
      if (block.type === 'tool_result' && reads.has(block.tool_use_id)) {
        Object.assign(reads.get(block.tool_use_id), { text: plainText(block.content), failed: block.is_error === true });
      }
    }
  }
  return run;
}

// Claude Code writes the transcript a little after the event, so wait for the report to appear.
function scanWhenWritten(transcript, lastMessage) {
  const written = () => run.handed.length || (!run.handsOver && run.last && run.last.trim() === lastMessage.trim());
  let run = scan(transcript);
  for (let n = 0; n < 15 && !written(); n += 1) {
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 200);
    run = scan(transcript);
  }
  return run;
}

// Skills the session had loaded before it started this agent. null when the call is not in that session file.
function skillsBefore(session, toolUseId) {
  const skills = new Set();
  for (const row of rows(session)) {
    const command = typeof row.message?.content === 'string' && row.message.content.match(/<command-name>\/?([^<]+)</);
    if (command) skills.add(command[1]);
    for (const block of blocks(row)) {
      if (block.type !== 'tool_use') continue;
      if (block.id === toolUseId) return [...skills];
      if (block.name === 'Skill' && block.input?.skill) skills.add(block.input.skill);
    }
  }
  return null;
}

function fenced(text) {
  const longest = Math.max(2, ...(text.match(/`+/g) ?? []).map((ticks) => ticks.length));
  const fence = '`'.repeat(longest + 1);
  return `${fence}\n${text}\n${fence}`;
}

function render({ agent, meta, run, report, skills }) {
  const shown = skills === null ? '확인하지 못함' : skills.join(', ') || '없음';
  const lines = [
    `# ${agent} 검토 로그`, '',
    `- 시작한 때: ${run.at ? new Date(run.at).toLocaleString('sv-SE') : '알 수 없음'}`,
    `- 설명: ${meta.description ?? '없음'}`,
    `- 작업 폴더: ${run.cwd || '알 수 없음'}`,
    `- 모델: ${meta.model ?? '알 수 없음'}`,
    `- 이 에이전트를 실행하기 전에 세션에서 쓴 스킬과 명령: ${shown}`, '',
    '## 보고', '', report, '',
    '## 에이전트가 받은 요청', '',
    ...run.requests.flatMap((request) => [fenced(request), '']),
    '## 읽은 파일', '',
  ];
  if (agent === 'nisaba:cold-reader') {
    // Drafts often sit in a temporary folder and change every round, so keep the text that was judged.
    for (const read of run.reads) lines.push(`### ${read.file}${read.failed ? ' (읽지 못함)' : ''}`, '', fenced(read.text), '');
  } else {
    for (const file of new Set(run.reads.map((read) => read.file))) lines.push(`- ${file}`);
  }
  return `${lines.join('\n').trimEnd()}\n`;
}

// true when saved, false when the agent stopped without a report.
function save(root, { agent, agentId, transcript, session, lastMessage }) {
  const run = lastMessage !== undefined ? scanWhenWritten(transcript, lastMessage) : scan(transcript);
  const report = run.handed.filter(Boolean).join('\n\n---\n\n') || lastMessage || run.last;
  if (!report) return false;
  let meta = {};
  try {
    meta = JSON.parse(fs.readFileSync(transcript.replace(/\.jsonl$/, '.meta.json'), 'utf8'));
  } catch { /* The log is still useful without the description. */ }
  const text = render({ agent, meta, run, report, skills: skillsBefore(session, meta.toolUseId) });
  // The agent id keeps one file per agent, so a resumed agent or a second --past-sessions replaces it.
  store.saveLog(path.join(root, ...DIR_PARTS, agent.split(':')[1]),
    `${store.fileBase(run.at)}-${agentId.slice(0, 8)}`, text, { replace: true });
  return true;
}

function pastSessions() {
  const root = store.privateRoot();
  if (!root) {
    process.stderr.write('Git 설정 luculent.privateRepo가 없어 저장하지 않았습니다.\n');
    process.exitCode = 1;
    return;
  }
  const count = { saved: 0, noReport: 0, failed: 0, dir: path.join(root, ...DIR_PARTS) };
  const projects = path.join(process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude'), 'projects');
  for (const name of fs.readdirSync(projects, { recursive: true })) {
    const found = /^agent-(.+)\.meta\.json$/.exec(path.basename(name));
    if (!found) continue;
    const metaFile = path.join(projects, name);
    try {
      const agent = JSON.parse(fs.readFileSync(metaFile, 'utf8')).agentType;
      if (!AGENTS.has(agent)) continue;
      const saved = save(root, {
        agent, agentId: found[1],
        transcript: metaFile.replace(/\.meta\.json$/, '.jsonl'),
        session: `${path.dirname(path.dirname(metaFile))}.jsonl`,
      });
      count[saved ? 'saved' : 'noReport'] += 1;
    } catch (error) {
      count.failed += 1;
      process.stderr.write(`${metaFile}: ${error.message}\n`);
    }
  }
  process.stdout.write(`${JSON.stringify(count)}\n`);
}

function hook() {
  try {
    const input = JSON.parse(fs.readFileSync(0, 'utf8'));
    if (!AGENTS.has(input.agent_type)) return;
    const root = store.privateRoot();
    if (!root) return;
    save(root, {
      agent: input.agent_type, agentId: input.agent_id, transcript: input.agent_transcript_path,
      session: input.transcript_path, lastMessage: input.last_assistant_message ?? '',
    });
  } catch (error) {
    // Only a notice: exit code 2 or a decision here would keep the agent running.
    process.stdout.write(JSON.stringify({ systemMessage: `Nisaba: 검토 로그를 저장하지 못했습니다. ${error.message}` }));
  }
}

if (process.argv.includes('--past-sessions')) pastSessions();
else hook();
