const { readFileSync, readdirSync } = require('node:fs');
const { join } = require('node:path');
const { classifyAttachment } = require('./guide.cjs');

const KIND = {
  question: '질문',
  command: '명령',
  queued: '작업 중 보낸 메시지',
  task: '백그라운드 작업 완료 알림',
  peer: '다른 세션이나 에이전트의 메시지',
  other: '그 밖의 입력',
};
// Command output that Claude Code records as a user line; nobody sent these to Claude.
const OUTPUT_TAGS = new Set(['local-command-stdout', 'local-command-caveat', 'bash-stdout', 'bash-stderr']);
// /luculent:luculent is the long name before 0.6.0, when Luculent was its own Claude Code plugin.
const LUCULENT_COMMANDS = new Set(['/luculent', '/nisaba:luculent', '/luculent:luculent']);
// The judge /luculent runs; luculent:guide-checker is its name before 0.6.0.
const JUDGES = new Set(['nisaba:guide-checker', 'luculent:guide-checker']);
// The file prepare gives the judge. A draft has its own name, so that the session record tells a judged
// draft, whose result is followed by the answer itself, from a judged earlier answer.
const ANSWER_FILE = 'answer.txt';
const DRAFT_FILE = 'draft.txt';
const JUDGES_DRAFT = /luculent-[^\\/\s]+[\\/]+draft\.txt/;

function readRows(file) {
  const rows = [];
  for (const line of readFileSync(file, 'utf8').split(/\r?\n/)) {
    if (!line.trim()) continue;
    try {
      const row = JSON.parse(line);
      if (row && typeof row === 'object' && !Array.isArray(row)) rows.push(row);
    } catch {
      // The last line of a session that is still being written can be cut off.
    }
  }
  return rows;
}

function blocksText(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content.filter((b) => b && b.type === 'text' && typeof b.text === 'string').map((b) => b.text).join('\n');
}

function stripReminders(text) {
  return text.replace(/^\s*(?:<system-reminder>[\s\S]*?<\/system-reminder>\s*)+/, '');
}

function timeOf(row, fallback) {
  const at = Date.parse(row.timestamp);
  return Number.isNaN(at) ? fallback : at;
}

const isUserLine = (row) => row.type === 'user' && row.message?.role === 'user';
const INTERRUPTED = '[Request interrupted by user';
const isInterrupt = (row) => !row.isMeta && stripReminders(blocksText(row.message.content)).trim().startsWith(INTERRUPTED);
const isAssistantLine = (row) => row.type === 'assistant' && row.message?.role === 'assistant';

// Returns the input a user line stands for, or null when the line is not an input.
function userInput(row) {
  if (row.isCompactSummary) return null;
  const content = row.message.content;
  if (Array.isArray(content) && content.some((b) => b && b.type === 'tool_result')) return null;
  if (row.isMeta) {
    if (row.origin?.kind !== 'peer') return null;
    return { kind: KIND.peer, label: '', text: blocksText(content).trim(), judge: JUDGES.has(row.origin.name) };
  }
  const text = stripReminders(blocksText(content)).trim();
  if (!text || text.startsWith(INTERRUPTED)) return null;
  const command = text.match(/<command-name>(\/[^<]*)<\/command-name>/);
  if (command) {
    const args = (text.match(/<command-args>([\s\S]*?)<\/command-args>/)?.[1] ?? '').trim();
    return { kind: KIND.command, label: command[1].trim(), text: `${command[1].trim()} ${args}`.trim() };
  }
  if (text.startsWith('<task-notification>')) return { kind: KIND.task, label: 'task-notification', text };
  const tag = text.match(/^<([A-Za-z][\w-]*)/);
  if (!tag || text.startsWith('<pasted_content')) return { kind: KIND.question, label: '', text };
  if (OUTPUT_TAGS.has(tag[1])) return null;
  return { kind: KIND.other, label: tag[1], text };
}

function queuedInput(attachment) {
  const text = blocksText(attachment.prompt).trim();
  if (attachment.commandMode === 'task-notification') return { kind: KIND.task, label: 'task-notification', text };
  if (attachment.origin?.kind === 'peer') {
    return { kind: KIND.peer, label: '', text, judge: JUDGES.has(attachment.origin.name) };
  }
  return { kind: KIND.queued, label: '', text };
}

// The Agent call a background task notification is about.
const noticeCall = (text) => text.match(/<tool-use-id>([^<]+)<\/tool-use-id>/)?.[1]?.trim() ?? null;

// Inputs and answers of the main conversation, with the Luculent records each input got.
// cutAtLastInput: prepare --session runs while Claude answers the last input, so that input and
// everything after it are left out. The previous answer is then the last one before that input,
// whether a /luculent input or the user's earlier request to check every answer started the run.
function extractSession(file, { versions, cutAtLastInput = false }) {
  const allRows = readRows(file);
  const whole = scan(allRows, versions);
  const cut = cutAtLastInput && whole.inputRows.length ? whole.inputRows.at(-1) : -1;
  if (cut < 0) return { ...whole.out, cutoffAt: null };
  return { ...scan(allRows.slice(0, cut), versions).out, cutoffAt: timeOf(allRows[cut], null) };
}

// One pass over the rows; inputRows[i] is the row where inputs[i] starts.
function scan(rows, versions) {
  const out = { startedAt: null, cwd: null, inputs: [], answers: [], hookFailures: [], hasLuculentRecords: false };
  const inputRows = [];
  const judgeCalls = new Set(); // ids of the Agent calls that ran the judge
  const finals = []; // last text block per input index
  let current = null;
  let open = false;
  let lastStart = null;
  let lastFull = null;
  let clock = null;
  let pendingQueued = new Set();
  let draftJudged = false; // the judge has a draft of the answer to `current`, not shown yet
  let working = false; // the last assistant line called a tool, so Claude is still answering `current`

  const addInput = (input, at, index) => {
    // The judge's report and notice are answered with Luculent's own report, not an answer to correct.
    const judge = input.judge === true || (input.kind === KIND.task && judgeCalls.has(noticeCall(input.text)));
    // A judge result that comes while Claude is still answering does not end that answer: what Claude
    // writes after it still answers the input before it.
    if (judge && working && current) return;
    // After the first result on a draft Claude shows the checked answer: it answers `current` too.
    const showsDraft = judge && draftJudged && current;
    draftJudged = false;
    if (showsDraft) return;
    current = { ...input, judge, at, record: null, recordMessage: null, lastStart, guide: lastFull ? lastFull.guide : null };
    out.inputs.push(current);
    inputRows.push(index);
    finals.push(null);
    open = true;
    working = false;
  };

  for (const [index, row] of rows.entries()) {
    if (row.isSidechain) continue;
    clock = timeOf(row, clock);
    if (out.startedAt === null && clock !== null) out.startedAt = clock;
    if (out.cwd === null && typeof row.cwd === 'string') out.cwd = row.cwd;

    const attachment = row.attachment;
    if (attachment && typeof attachment === 'object') {
      if (attachment.type === 'queued_command') {
        const input = queuedInput(attachment);
        addInput(input, clock, index);
        pendingQueued.add(input.text);
        continue;
      }
      const record = classifyAttachment(attachment, versions);
      if (!record) continue;
      if (record.event === 'SessionStart') {
        out.hasLuculentRecords = true;
        lastStart = { at: clock, kind: record.kind === 'fail' ? 'fail' : 'full' };
        if (record.kind === 'full') lastFull = { at: clock, guide: record.guide };
      } else if (record.event === 'UserPromptSubmit') {
        out.hasLuculentRecords = true;
        // Position rule: the first record before the next input or assistant line belongs to the open input.
        if (open && current && current.record === null) {
          current.record = record.kind;
          current.recordMessage = record.message ?? null;
        }
      }
      if (record.kind === 'fail' && record.event !== 'SubagentStart') {
        out.hookFailures.push({ event: record.event, message: record.message });
      }
      continue;
    }

    if (isUserLine(row)) {
      const input = userInput(row);
      if (!input) {
        // The user stopped Claude: the answer has ended even when its last line called a tool.
        if (isInterrupt(row)) working = false;
        continue;
      }
      // The same message can be recorded both as a queued attachment and as a user line.
      if (pendingQueued.has(input.text)) continue;
      addInput(input, clock, index);
      continue;
    }

    if (isAssistantLine(row)) {
      open = false;
      pendingQueued = new Set();
      if (row.message.model === '<synthetic>' || !current) continue;
      const blocks = Array.isArray(row.message.content) ? row.message.content : [];
      working = blocks.some((block) => block && block.type === 'tool_use');
      for (const block of blocks) {
        if (block && block.type === 'tool_use' && JUDGES.has(block.input?.subagent_type)) {
          judgeCalls.add(block.id);
          draftJudged = JUDGES_DRAFT.test(String(block.input.prompt ?? ''));
        }
        if (block && block.type === 'text' && typeof block.text === 'string' && block.text.trim()) {
          finals[finals.length - 1] = block.text;
        }
      }
    }
  }

  out.inputs.forEach((input, i) => {
    if (finals[i] !== null) out.answers.push({ n: out.answers.length + 1, input: i, final: finals[i] });
  });
  return { out, inputRows };
}

// The input a draft answers: the last one that is not a judge result. Messages sent while Claude was
// working on an input are answered together with it, so their text is added to that input.
function draftInput(inputs) {
  const open = inputs.filter((input) => !input.judge);
  let first = open.length - 1;
  while (first > 0 && open[first].kind === KIND.queued) first -= 1;
  if (first < 0) return null;
  return { ...open[first], text: open.slice(first).map((input) => input.text).join('\n\n') };
}

// Luculent failures recorded in subagent logs that started before `untilMs`.
function subagentFailures(dir, untilMs, versions) {
  const failures = [];
  let names;
  try {
    names = readdirSync(dir).filter((name) => name.endsWith('.jsonl')).sort();
  } catch {
    return failures;
  }
  for (const name of names) {
    const rows = readRows(join(dir, name));
    const first = rows.find((row) => !Number.isNaN(Date.parse(row.timestamp)));
    if (untilMs !== null && untilMs !== undefined && first && Date.parse(first.timestamp) >= untilMs) continue;
    for (const row of rows) {
      if (!row.attachment) continue;
      const record = classifyAttachment(row.attachment, versions);
      if (record && record.event === 'SubagentStart' && record.kind === 'fail') failures.push({ message: record.message });
    }
  }
  return failures;
}

module.exports = { extractSession, draftInput, subagentFailures, KIND, LUCULENT_COMMANDS, ANSWER_FILE, DRAFT_FILE };
