// /luculent: turn a Claude Code session log into a per-answer guide check log.
// Subcommands print only paths and counts; conversation text stays in files.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { loadVersions, installedGuide, guideItems } = require('./lib/guide.cjs');
const { extractSession, readSubagents } = require('./lib/session.cjs');
const { parseVerdicts, checkVerdicts, renderLog } = require('./lib/render.cjs');
const { resolveLogDir, fileBase, checkLogDir, saveLog } = require('./lib/store.cjs');
const { Stop } = require('./lib/stop.cjs');

const PLUGIN_ROOT = path.resolve(__dirname, '..', '..', '..');
const USAGE = '사용법: luculent.cjs prepare (--session <세션 번호> | --file <세션 기록 경로>) | finish --workdir <폴더> | cleanup --workdir <폴더>';
const DEFAULT_BATCH_CHARS = 60000;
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

function answerBlock(answer, input) {
  return [
    `=== 답변 ${answer.n} 시작 · 입력 종류: ${input.kind} ===`,
    '--- 입력 ---',
    clip(input.text),
    '--- 최종 답변 ---',
    answer.final,
    `=== 답변 ${answer.n} 끝 ===`,
  ].join('\n');
}

function prepare(opts) {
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
  const limit = opts['batch-chars'] === undefined ? DEFAULT_BATCH_CHARS : Number(opts['batch-chars']);
  if (!Number.isInteger(limit) || limit < 1) throw new Stop(USAGE);

  const versions = loadVersions(PLUGIN_ROOT);
  const installed = installedGuide(PLUGIN_ROOT);
  const extract = extractSession(file, { versions, cutAtLastLuculent: current });
  const subagents = readSubagents(file.replace(/\.jsonl$/i, '') + path.sep + 'subagents', extract.cutoffAt, versions);
  // finish checks again: the setting or .gitignore can change while the judges run.
  checkLogDir(resolveLogDir(configDir()), fileBase(extract.startedAt, extract.firstQuestion));

  const workdir = fs.mkdtempSync(path.join(os.tmpdir(), 'luculent-'));
  try {
    return writeBatches(workdir, extract, subagents, installed, limit, current);
  } catch (error) {
    fs.rmSync(workdir, { recursive: true, force: true });
    throw error;
  }
}

function writeBatches(workdir, extract, subagents, installed, limit, current) {
  const criteria = [];
  const batches = [];
  const criterionOf = (guide) => {
    let k = criteria.findIndex((c) => c.guide === guide);
    if (k < 0) {
      k = criteria.length;
      criteria.push({ file: path.join(workdir, `criteria-${k + 1}.md`), guide });
    }
    return k;
  };
  // Answers judged with different guides never share a batch.
  const groups = new Map();
  for (const answer of extract.answers) {
    const k = criterionOf(extract.inputs[answer.input].guide ?? installed);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(answer);
  }
  for (const [k, answers] of groups) {
    let open = null;
    for (const answer of answers) {
      const block = answerBlock(answer, extract.inputs[answer.input]);
      if (!open || (open.size > 0 && open.size + block.length > limit)) {
        open = { criteria: k, answers: [], blocks: [], size: 0 };
        batches.push(open);
      }
      open.answers.push(answer.n);
      open.blocks.push(block);
      open.size += block.length;
    }
  }

  criteria.forEach((c) => writePrivate(c.file, criteriaText(c.guide)));
  const listed = batches.map((batch, i) => {
    const criteriaFile = criteria[batch.criteria].file;
    const batchFile = path.join(workdir, `batch-${i + 1}.txt`);
    writePrivate(batchFile, `판정 기준 파일: ${path.basename(criteriaFile)}\n\n${batch.blocks.join('\n\n')}\n`);
    return { batch: batchFile, criteria: criteriaFile, result: path.join(workdir, `result-${i + 1}.json`), answers: batch.answers };
  });
  const state = {
    current, extract, subagents, installedGuide: installed,
    criteria: criteria.map((c) => ({ file: path.basename(c.file), guide: c.guide })),
    batches: batches.map((b, i) => ({ criteria: b.criteria, result: path.basename(listed[i].result), answers: b.answers })),
  };
  writePrivate(path.join(workdir, 'state.json'), JSON.stringify(state));
  return {
    workdir,
    answers: extract.answers.length,
    batches: listed.map(({ batch, criteria: c, result }) => ({ batch, criteria: c, result })),
  };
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
  const byNumber = new Map(state.extract.answers.map((a) => [a.n, a]));
  const checked = {};
  state.batches.forEach((batch, i) => {
    let verdicts = null;
    try {
      verdicts = parseVerdicts(fs.readFileSync(path.join(workdir, batch.result), 'utf8'));
    } catch {
      verdicts = null;
    }
    if (!verdicts) throw new Stop(`판정 결과 ${i + 1}번을 읽지 못했습니다(${batch.result}).`, 2);
    const answers = batch.answers.map((n) => byNumber.get(n));
    Object.assign(checked, checkVerdicts(verdicts, answers, state.criteria[batch.criteria].guide));
  });
  const { text, summary } = renderLog(state, checked);
  let log;
  try {
    log = saveLog(resolveLogDir(configDir()), fileBase(state.extract.startedAt, state.extract.firstQuestion), text);
  } catch (error) {
    if (error instanceof Stop) throw error;
    throw new Stop(`로그 문서를 저장하지 못했습니다(${error.code ?? error.name}).`, 4);
  }
  fs.rmSync(workdir, { recursive: true, force: true });
  return { log, ...summary };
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
