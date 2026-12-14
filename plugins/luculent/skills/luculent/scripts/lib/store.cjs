// Where the log goes and how it is written. The log holds conversation text, so it is
// only written to a folder Git ignores, never to a tracked one.
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { Stop } = require('./stop.cjs');

const LOG_PARTS = ['luculent', 'logs'];

function git(args) {
  return spawnSync('git', args, { encoding: 'utf8', windowsHide: true });
}

function resolveLogDir(configDir) {
  const config = git(['config', '--global', '--get', 'luculent.privateRepo']);
  if (config.status !== 0) return path.join(configDir, ...LOG_PARTS);
  const value = config.stdout.trim();
  const refuse = (why) => new Stop(`로그 문서를 저장하지 않았습니다. Git 설정 luculent.privateRepo가 ${why}`, 4);
  if (!path.isAbsolute(value)) throw refuse('절대 경로가 아닙니다.');
  let root;
  try {
    root = fs.realpathSync(value);
  } catch {
    throw refuse('가리키는 폴더가 없습니다.');
  }
  const top = git(['-C', root, 'rev-parse', '--show-toplevel']);
  if (top.status !== 0 || path.relative(root, fs.realpathSync(top.stdout.trim())) !== '') {
    throw refuse('Git 저장소의 최상위 폴더를 가리키지 않습니다.');
  }
  return path.join(root, 'evals', 'private', ...LOG_PARTS);
}

const pad = (n) => String(n).padStart(2, '0');

// <date>-<time>-<start of the input>: the input whose answer was corrected.
function fileBase(at0, title) {
  const at = new Date(at0 ?? Date.now());
  const stamp = `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}-${pad(at.getHours())}${pad(at.getMinutes())}`;
  const cleaned = String(title ?? '')
    .replace(/<[^>]*>/g, ' ')
    // Characters Windows does not allow in file names, and control characters.
    .replace(/[\\/:*?"<>|\u0000-\u001f\u007f]/g, ' ')
    .trim()
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-');
  const head = Array.from(cleaned).slice(0, 30).join('').replace(/[.\-\s]+$/, '').replace(/^[.\-]+/, '');
  return `${stamp}-${head || '답변'}`;
}

// The nearest folder of `dir` that already exists, and the parts below it still to create.
function existingAncestor(dir) {
  const missing = [];
  let current = path.resolve(dir);
  while (!fs.existsSync(current)) {
    missing.unshift(path.basename(current));
    const parent = path.dirname(current);
    if (parent === current) break;
    current = parent;
  }
  return { base: fs.realpathSync(current), missing };
}

// Where the log would go, and a check that Git ignores a file there. Throws when it would not.
function locate(dir, base) {
  const { base: existing, missing } = existingAncestor(dir);
  const target = path.join(existing, ...missing);
  const top = git(['-C', existing, 'rev-parse', '--show-toplevel']);
  const repo = top.status === 0 ? fs.realpathSync(top.stdout.trim()) : null;
  const refuse = new Stop(`로그 문서를 저장하지 않았습니다. ${target}는 Git 작업 폴더 안에 있고 Git이 이 경로를 무시하지 않습니다.`, 4);
  const ignored = (file) => !repo || git(['-C', repo, 'check-ignore', '-q', '--', path.relative(repo, file)]).status === 0;
  // Check before creating any folder, so a refused save leaves nothing behind.
  if (!ignored(path.join(target, `${base}.md`))) throw refuse;
  return { existing, missing, target, ignored, refuse };
}

// prepare calls this so a refused save stops the run before any judging is paid for.
function checkLogDir(dir, base) {
  locate(dir, base);
}

function saveLog(dir, base, text) {
  const { existing, missing, target, ignored, refuse } = locate(dir, base);

  let made = existing;
  for (const part of missing) {
    made = path.join(made, part);
    try {
      fs.mkdirSync(made, { mode: 0o700 });
    } catch (error) {
      if (error.code !== 'EEXIST') throw error;
    }
  }
  for (let n = 1; n < 1000; n += 1) {
    const name = n === 1 ? `${base}.md` : `${base}-${n}.md`;
    const file = path.join(target, name);
    if (!ignored(file)) throw refuse;
    try {
      fs.writeFileSync(file, text, { encoding: 'utf8', mode: 0o600, flag: 'wx' });
      return file;
    } catch (error) {
      if (error.code !== 'EEXIST') throw error;
    }
  }
  throw new Stop('로그 문서를 저장하지 않았습니다. 같은 이름의 파일이 너무 많습니다.', 4);
}

module.exports = { resolveLogDir, fileBase, checkLogDir, saveLog };
