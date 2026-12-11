const { readFileSync, readdirSync } = require('node:fs');
const { join } = require('node:path');
const { classifyAttachment } = require('./guide.cjs');
const { language } = require('./language.cjs');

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
const LUCULENT_COMMANDS = new Set(['/luculent', '/luculent:luculent']);

function readRows(file) {
  const rows = [];
  let malformed = 0;
  for (const line of readFileSync(file, 'utf8').split(/\r?\n/)) {
    if (!line.trim()) continue;
    try {
      const row = JSON.parse(line);
      if (row && typeof row === 'object' && !Array.isArray(row)) rows.push(row);
      else malformed += 1;
    } catch {
      // The last line of a session that is still being written can be cut off.
      malformed += 1;
    }
  }
  return { rows, malformed };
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
const isAssistantLine = (row) => row.type === 'assistant' && row.message?.role === 'assistant';

// Returns the input a user line stands for, or null when the line is not an input.
function userInput(row) {
  if (row.isCompactSummary) return null;
  const content = row.message.content;
  if (Array.isArray(content) && content.some((b) => b && b.type === 'tool_result')) return null;
  if (row.isMeta) {
    return row.origin?.kind === 'peer' ? { kind: KIND.peer, label: '', text: blocksText(content).trim() } : null;
  }
  const text = stripReminders(blocksText(content)).trim();
  if (!text || text.startsWith('[Request interrupted by user')) return null;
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
  if (attachment.origin?.kind === 'peer') return { kind: KIND.peer, label: '', text };
  return { kind: KIND.queued, label: '', text };
}

function countTools(content, ...targets) {
  if (!Array.isArray(content)) return;
  for (const block of content) {
    if (!block || block.type !== 'tool_use') continue;
    let name = null;
    let key = null;
    if (block.name === 'Skill') [name, key] = [block.input?.skill, 'skills'];
    if (block.name === 'Agent' || block.name === 'Task') [name, key] = [block.input?.subagent_type, 'agents'];
    if (!name) continue;
    for (const target of targets) target[key][name] = (target[key][name] ?? 0) + 1;
  }
}

function lastLuculentIndex(rows) {
  let found = -1;
  rows.forEach((row, i) => {
    if (row.isSidechain || !isUserLine(row) || row.isMeta) return;
    const input = userInput(row);
    if (input && input.kind === KIND.command && LUCULENT_COMMANDS.has(input.label)) found = i;
  });
  return found;
}

function extractSession(file, { versions, cutAtLastLuculent = false }) {
  const { rows: allRows, malformed } = readRows(file);
  const cut = cutAtLastLuculent ? lastLuculentIndex(allRows) : -1;
  const rows = cut >= 0 ? allRows.slice(0, cut) : allRows;
  const out = {
    startedAt: null, cwd: null, firstQuestion: null, malformedLines: malformed,
    inputs: [], answers: [], sessionStart: { full: 0, fail: 0 }, hookFailures: [],
    unattachedRecords: 0, multiRecordInputs: 0, hasLuculentRecords: false,
    commands: {}, skills: {}, agents: {}, cutoffAt: cut >= 0 ? timeOf(allRows[cut], null) : null,
  };
  const texts = []; // text blocks per input index
  let current = null;
  let open = false;
  let lastStart = null;
  let lastFull = null;
  let clock = null;
  let pendingQueued = new Set();

  const addInput = (input, at) => {
    current = {
      ...input, at, record: null, recordMessage: null, records: 0,
      lastStart, guide: lastFull ? lastFull.guide : null, answer: null, skills: {}, agents: {},
    };
    out.inputs.push(current);
    texts.push([]);
    open = true;
    if (input.kind === KIND.command) out.commands[input.label] = (out.commands[input.label] ?? 0) + 1;
    if (input.kind === KIND.question && out.firstQuestion === null) out.firstQuestion = input.text;
  };

  for (const row of rows) {
    if (row.isSidechain) continue;
    clock = timeOf(row, clock);
    if (out.startedAt === null && clock !== null) out.startedAt = clock;
    if (out.cwd === null && typeof row.cwd === 'string') out.cwd = row.cwd;

    const attachment = row.attachment;
    if (attachment && typeof attachment === 'object') {
      if (attachment.type === 'queued_command') {
        const input = queuedInput(attachment);
        addInput(input, clock);
        pendingQueued.add(input.text);
        continue;
      }
      const record = classifyAttachment(attachment, versions);
      if (!record) continue;
      if (record.event === 'SessionStart') {
        out.hasLuculentRecords = true;
        lastStart = { at: clock, kind: record.kind === 'fail' ? 'fail' : 'full' };
        if (record.kind === 'full') {
          lastFull = { at: clock, guide: record.guide };
          out.sessionStart.full += 1;
        } else if (record.kind === 'fail') {
          out.sessionStart.fail += 1;
        }
      } else if (record.event === 'UserPromptSubmit') {
        out.hasLuculentRecords = true;
        if (open && current) {
          current.records += 1;
          if (current.records === 1) {
            current.record = record.kind;
            current.recordMessage = record.message ?? null;
          } else if (current.records === 2) {
            out.multiRecordInputs += 1;
          }
        } else {
          out.unattachedRecords += 1;
        }
      }
      if (record.kind === 'fail' && record.event !== 'SubagentStart') {
        out.hookFailures.push({ event: record.event, message: record.message });
      }
      continue;
    }

    if (isUserLine(row)) {
      const input = userInput(row);
      if (!input) continue;
      // The same message can be recorded both as a queued attachment and as a user line.
      if (pendingQueued.has(input.text)) continue;
      addInput(input, clock);
      continue;
    }

    if (isAssistantLine(row)) {
      open = false;
      pendingQueued = new Set();
      if (row.message.model === '<synthetic>') continue;
      const content = row.message.content;
      countTools(content, out, ...(current ? [current] : []));
      if (!current) continue;
      for (const block of Array.isArray(content) ? content : []) {
        if (block && block.type === 'text' && typeof block.text === 'string' && block.text.trim()) {
          texts[texts.length - 1].push(block.text);
        }
      }
    }
  }

  out.inputs.forEach((input, i) => {
    const blocks = texts[i];
    if (!blocks.length) return;
    const progress = { ko: 0, en: 0, none: 0 };
    for (const block of blocks.slice(0, -1)) progress[language(block) ?? 'none'] += 1;
    const final = blocks[blocks.length - 1];
    const answer = {
      n: out.answers.length + 1, input: i, skills: input.skills, agents: input.agents,
      progress, finalLanguage: language(final), final,
    };
    input.answer = answer.n;
    out.answers.push(answer);
  });
  for (const input of out.inputs) delete input.records;
  return out;
}

// Subagent logs: count guide deliveries, failures and the skills and agents they ran.
function readSubagents(dir, untilMs, versions) {
  const out = { full: 0, fail: 0, failures: [], skills: {}, agents: {} };
  let names;
  try {
    names = readdirSync(dir).filter((name) => name.endsWith('.jsonl')).sort();
  } catch {
    return out;
  }
  for (const name of names) {
    const { rows } = readRows(join(dir, name));
    const first = rows.find((row) => !Number.isNaN(Date.parse(row.timestamp)));
    if (untilMs !== null && untilMs !== undefined && first && Date.parse(first.timestamp) >= untilMs) continue;
    for (const row of rows) {
      if (row.attachment) {
        const record = classifyAttachment(row.attachment, versions);
        if (record && record.event === 'SubagentStart') {
          if (record.kind === 'full') out.full += 1;
          if (record.kind === 'fail') {
            out.fail += 1;
            out.failures.push({ message: record.message });
          }
        }
      } else if (isAssistantLine(row)) {
        countTools(row.message.content, out);
      }
    }
  }
  return out;
}

module.exports = { extractSession, readSubagents, KIND };
