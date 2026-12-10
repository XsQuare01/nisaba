// Store a private regression example separately from the GitHub publisher.
const { spawnSync } = require('node:child_process');
const { createHash, randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

function save() {
  const config = spawnSync('git', ['config', '--global', '--get', 'luculent.privateRepo'], { encoding: 'utf8' });
  if (config.status === 1) return '이 PC에 비공개 예문 저장소가 설정되지 않았습니다.';
  if (config.status !== 0 || !path.isAbsolute(config.stdout.trim())) throw new Error();
  const root = fs.realpathSync(config.stdout.trim());
  const top = spawnSync('git', ['-C', root, 'rev-parse', '--show-toplevel'], { encoding: 'utf8' });
  if (top.status !== 0 || path.relative(root, fs.realpathSync(top.stdout.trim())) !== '') throw new Error();

  const example = JSON.parse(fs.readFileSync(0, 'utf8'));
  if (Object.keys(example).length !== 2 || ['sentence', 'feedback'].some(key =>
    typeof example[key] !== 'string' || !example[key].trim() || example[key].length > 4000)) throw new Error();
  const content = JSON.stringify({ sentence: example.sentence, feedback: example.feedback }, null, 2) + '\n';
  const name = createHash('sha256').update(content).digest('hex') + '.json';
  const parts = ['evals', 'private', 'luculent', 'examples'];
  const pendingName = randomUUID() + '.json';
  for (const file of [name, pendingName]) {
    const relative = path.join(...parts, file);
    if (spawnSync('git', ['-C', root, 'check-ignore', '-q', '--', relative]).status !== 0) throw new Error();
  }
  let dir = root;
  for (const part of parts) {
    dir = path.join(dir, part);
    try { fs.mkdirSync(dir, { mode: 0o700 }); } catch (e) { if (e.code !== 'EEXIST') throw e; }
    if (!fs.lstatSync(dir).isDirectory() || path.relative(dir, fs.realpathSync(dir)) !== '') throw new Error();
  }
  const pending = path.join(dir, pendingName);
  const fd = fs.openSync(pending, 'wx', 0o600);
  try {
    try {
      fs.writeFileSync(fd, content);
    } finally {
      fs.closeSync(fd);
    }
    fs.renameSync(pending, path.join(dir, name));
  } finally {
    fs.rmSync(pending, { force: true });
  }
  return '원문과 사용자의 지적을 이 PC에 보관했습니다.';
}

try {
  console.log(save());
} catch {
  console.error('비공개 예문을 저장하지 못했습니다. 입력 형식, 저장소 경로와 Git 제외 설정을 확인하세요.');
  process.exitCode = 1;
}
