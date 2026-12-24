// /luculent: correct the previous answer against the Luculent writing guide and log each fix.
// Subcommands print only paths and counts; conversation text stays in files.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { loadVersions, installedGuide, guideItems } = require('./lib/guide.cjs');
const {
  extractSession, draftInput, subagentFailures, KIND, LUCULENT_COMMANDS, ANSWER_FILE, DRAFT_FILE,
} = require('./lib/session.cjs');
const { parseFixes, applyFixes, renderLog } = require('./lib/render.cjs');
const { resolveLogDir, fileBase, checkLogDir, saveLog } = require('./lib/store.cjs');
const { Stop } = require('./lib/stop.cjs');

const PLUGIN_ROOT = path.resolve(__dirname, '..', '..', '..');
const USAGE = '사용법: luculent.cjs prepare (--session <세션 번호> [--draft <초안 경로>] | --file <세션 기록 경로>) | finish --workdir <폴더> | cleanup --workdir <폴더>';
const INPUT_CHARS = 4000;

function options(args) {
  const out = {};
  for (let i = 0; i < args.length; i += 2) {
    if (!args[i].startsWith('--') || args[i + 1] === undefined) throw new Stop(USAGE);
    out[args[i].slice(2)] = args[i + 1];
  }
  return out;
}

function configDir() {
  return process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude');
}

function findSession(id) {
  const notFound = new Stop('Claude Code 세션 기록을 찾지 못했습니다. /luculent는 Claude Code 세션에서만 쓸 수 있습니다.', 3);
  if (!/^[0-9A-Za-z][0-9A-Za-z-]*$/.test(id)) throw notFound;
  const projects = path.join(configDir(), 'projects');
  let folders = [];
  try {
    folders = fs.readdirSync(projects, { withFileTypes: true }).filter((d) => d.isDirectory());
  } catch {
    throw notFound;
  }
  for (const folder of folders) {
    const file = path.join(projects, folder.name, `${id}.jsonl`);
    if (fs.existsSync(file)) return file;
  }
  throw notFound;
}

function writePrivate(file, text) {
  fs.writeFileSync(file, text, { encoding: 'utf8', mode: 0o600, flag: 'wx' });
}

function clip(text) {
  if (text.length <= INPUT_CHARS) return text;
  return `${text.slice(0, INPUT_CHARS)}\n…(뒤 ${text.length - INPUT_CHARS}자 생략)`;
}

function criteriaText(guide) {
  const phrases = guideItems(guide).map((item) => `- ${item.phrase}`).join('\n');
  return `# 판정 기준\n\n## 지침 항목의 첫 구절\n\n${phrases}\n\n## 지침 원문\n\n${guide}\n`;
}

// Failures with the same message are reported once, with how many times they happened.
function countFailures(failures) {
  const counts = new Map();
  for (const f of failures) counts.set(f.message, (counts.get(f.message) ?? 0) + 1);
  return [...counts].map(([message, count]) => ({ message, count }));
}

// Luculent's own report: the answer to an earlier /luculent, or to its judge's report and notice
// when the judge ran in the background.
const isLuculentReport = (input) => (input.kind === KIND.command && LUCULENT_COMMANDS.has(input.label)) || input.judge;

function readDraft(value) {
  let text;
  try {
    text = fs.readFileSync(path.resolve(value), 'utf8');
  } catch {
    throw new Stop('초안 파일을 찾지 못했습니다. 경로를 확인하세요.');
  }
  text = text.replace(/^\uFEFF/, '').trimEnd();
  if (!text.trim()) throw new Stop('초안 파일이 비어 있습니다.');
  return text;
}

// --draft: judge an answer Claude has not shown yet. Only the answer comes from the draft; the input,
// its time and the guide records come from the session, which Claude is answering now.
function prepare(opts) {
  if (opts.draft !== undefined && opts.session === undefined) throw new Stop(USAGE);
  const draft = opts.draft === undefined ? null : readDraft(opts.draft);
  let file;
  let current = false;
  if (opts.session !== undefined) {
    file = findSession(opts.session);
    current = true;
  } else if (opts.file !== undefined) {
    file = path.resolve(opts.file);
    if (!fs.existsSync(file) || !fs.statSync(file).isFile()) throw new Stop('세션 기록 파일을 찾지 못했습니다. 경로를 확인하세요.');
  } else {
    throw new Stop(USAGE);
  }

  const versions = loadVersions(PLUGIN_ROOT);
  const extract = extractSession(file, { versions, cutAtLastInput: current && draft === null });
  const subagentDir = file.replace(/\.jsonl$/i, '') + path.sep + 'subagents';
  const hookFailures = countFailures([...extract.hookFailures, ...subagentFailures(subagentDir, extract.cutoffAt, versions)]);
  const noLuculentRecords = !extract.hasLuculentRecords;
  let answer;
  let input;
  if (draft !== null) {
    input = draftInput(extract.inputs);
    answer = input && { final: draft, draft: true };
  } else {
    answer = extract.answers.filter((a) => !isLuculentReport(extract.inputs[a.input])).at(-1);
    input = answer && extract.inputs[answer.input];
  }
  if (!answer) return { workdir: null, hookFailures, noLuculentRecords };

  const base = fileBase(input.at);
  // finish checks again: the setting or .gitignore can change while the judge runs.
  checkLogDir(resolveLogDir(configDir()), base);

  const installed = installedGuide(PLUGIN_ROOT);
  const workdir = fs.mkdtempSync(path.join(os.tmpdir(), 'luculent-'));
  try {
    const files = {
      answer: path.join(workdir, draft === null ? ANSWER_FILE : DRAFT_FILE),
      criteria: path.join(workdir, 'criteria.md'),
      result: path.join(workdir, 'result.json'),
    };
    writePrivate(files.answer, `=== 입력 · 종류: ${input.kind} ===\n${clip(input.text)}\n=== 최종 답변 ===\n${answer.final}\n`);
    writePrivate(files.criteria, criteriaText(input.guide ?? installed));
    const state = {
      startedAt: extract.startedAt, cwd: extract.cwd, answers: extract.answers.length,
      input, answer, base, installedGuide: installed, hookFailures, noLuculentRecords,
    };
    writePrivate(path.join(workdir, 'state.json'), JSON.stringify(state));
    return { workdir, ...files, hookFailures, noLuculentRecords };
  } catch (error) {
    fs.rmSync(workdir, { recursive: true, force: true });
    throw error;
  }
}

// Only a folder prepare made: directly under the OS temp folder, named luculent-*.
function ownWorkdir(value) {
  if (!value) throw new Stop(USAGE);
  const dir = path.resolve(value);
  let real;
  try {
    real = fs.realpathSync(dir);
  } catch {
    throw new Stop('작업 폴더를 찾지 못했습니다.');
  }
  const temp = fs.realpathSync(os.tmpdir());
  if (path.dirname(real) !== temp || !path.basename(real).startsWith('luculent-') || !fs.statSync(real).isDirectory()) {
    throw new Stop('/luculent가 만든 작업 폴더가 아니어서 건드리지 않았습니다.');
  }
  return real;
}

function finish(opts) {
  const workdir = ownWorkdir(opts.workdir);
  let state;
  try {
    state = JSON.parse(fs.readFileSync(path.join(workdir, 'state.json'), 'utf8'));
  } catch {
    throw new Stop('작업 폴더의 state.json을 읽지 못했습니다. /luculent를 다시 실행하세요.');
  }
  let fixes = null;
  try {
    fixes = parseFixes(fs.readFileSync(path.join(workdir, 'result.json'), 'utf8'));
  } catch {
    fixes = null;
  }
  if (!fixes) throw new Stop('판정 결과를 읽지 못했습니다(result.json).', 2);
  const { hookFailures, noLuculentRecords } = state;
  const none = { log: null, corrected: null, fixes: 0, skipped: 0, hookFailures, noLuculentRecords };
  if (!fixes.length) {
    fs.rmSync(workdir, { recursive: true, force: true });
    return none;
  }

  const outcome = applyFixes(state.answer.final, fixes, state.input.guide ?? state.installedGuide);
  let log;
  try {
    log = saveLog(resolveLogDir(configDir()), state.base, renderLog(state, outcome));
  } catch (error) {
    if (error instanceof Stop) throw error;
    throw new Stop(`로그 문서를 저장하지 못했습니다(${error.code ?? error.name}).`, 4);
  }
  let corrected = null;
  if (outcome.corrected !== null) {
    // Claude reads this file to show the corrected answer, then runs cleanup.
    corrected = path.join(workdir, 'corrected.md');
    writePrivate(corrected, outcome.corrected);
  } else {
    fs.rmSync(workdir, { recursive: true, force: true });
  }
  return { ...none, log, corrected, fixes: outcome.applied.length, skipped: outcome.skipped.length };
}

function cleanup(opts) {
  const workdir = ownWorkdir(opts.workdir);
  fs.rmSync(workdir, { recursive: true, force: true });
  return { removed: workdir };
}

const COMMANDS = { prepare, finish, cleanup };

function main(argv) {
  const [name, ...rest] = argv;
  const command = COMMANDS[name];
  if (!command) throw new Stop(USAGE);
  process.stdout.write(`${JSON.stringify(command(options(rest)))}\n`);
}

if (require.main === module) {
  try {
    main(process.argv.slice(2));
  } catch (error) {
    if (error instanceof Stop) {
      process.stderr.write(`${error.message}\n`);
      process.exitCode = error.exitCode;
    } else {
      process.stderr.write(`예상하지 못한 오류로 멈췄습니다(${error.code ?? error.name}).\n`);
      process.exitCode = 1;
    }
  }
}

module.exports = { options, configDir, main, COMMANDS, PLUGIN_ROOT };
