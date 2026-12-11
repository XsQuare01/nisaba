// Check the judge's answers against the original text and write the log document.
const { guideItems } = require('./guide.cjs');

const LANGUAGE = { ko: '한국어', en: '영어', none: '분류 안 됨' };
const pad = (n) => String(n).padStart(2, '0');
const clock = (ms) => {
  const at = new Date(ms);
  return `${pad(at.getHours())}:${pad(at.getMinutes())}`;
};
const day = (ms) => {
  const at = new Date(ms);
  return `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())} ${clock(ms)}`;
};
// A time inside the session: the date is written only when it differs from the session's start date,
// so a session resumed on a later day does not look out of order.
const within = (ms, startedAt) => {
  if (ms === null || ms === undefined) return '--:--';
  if (startedAt === null || startedAt === undefined) return day(ms);
  return day(ms).slice(0, 10) === day(startedAt).slice(0, 10) ? clock(ms) : day(ms);
};
// Compare text the way a reader would: same characters, any run of whitespace equal.
const normalize = (text) => String(text ?? '').normalize('NFC').replace(/\s+/g, ' ').trim();
const oneLine = (text) => String(text ?? '').replace(/\s+/g, ' ').trim();

// Returns null when `raw` is not the JSON array the judge must return.
function parseVerdicts(raw) {
  let text = String(raw).trim();
  const fenced = text.match(/^```[\w-]*[ \t]*\r?\n([\s\S]*?)\r?\n?```$/);
  if (fenced) text = fenced[1].trim();
  try {
    const value = JSON.parse(text);
    return Array.isArray(value) ? value : null;
  } catch {
    return null;
  }
}

// For each answer of the batch: the violations whose quote is in the final answer, and the rest.
// An answer the judge left out stays absent, so the log can say it was not judged.
function checkVerdicts(verdicts, answers, guide) {
  const phrases = guideItems(guide).map((item) => item.phrase);
  const guideText = normalize(guide);
  const finals = new Map(answers.map((a) => [a.n, normalize(a.final)]));
  const checked = {};
  for (const entry of verdicts) {
    if (!entry || !finals.has(entry.answer) || checked[entry.answer]) continue;
    const result = { violations: [], notFound: [] };
    for (const v of Array.isArray(entry.violations) ? entry.violations : []) {
      if (!v || typeof v !== 'object') continue;
      const item = typeof v.item === 'string' && phrases.includes(v.item.trim()) ? v.item.trim() : null;
      const rule = typeof v.rule === 'string' && normalize(v.rule) && guideText.includes(normalize(v.rule))
        ? oneLine(v.rule) : null;
      const quote = oneLine(v.quote);
      const line = { item, rule, quote, reason: oneLine(v.reason) };
      if (quote && finals.get(entry.answer).includes(normalize(v.quote))) result.violations.push(line);
      else result.notFound.push(line);
    }
    checked[entry.answer] = result;
  }
  return checked;
}

function head(v) {
  const rule = v.rule ? `의 「${v.rule}」` : '';
  return v.item ? `「${v.item}」 항목${rule}` : `항목을 알 수 없는 지적${rule}`;
}
const violationLine = (v) => `${head(v)}: 「${v.quote}」 — ${v.reason}`;
const notFoundLine = (v) => `${head(v)}: ${v.quote || '(문장 없음)'} (답변에서 찾지 못함) — ${v.reason}`;

function fence(text) {
  const longest = Math.max(0, ...(text.match(/`+/g) ?? []).map((run) => run.length));
  const marks = '`'.repeat(Math.max(3, longest + 1));
  return `${marks}\n${text}\n${marks}`;
}

function preview(input) {
  if (input.kind === '명령') return `\`${input.label}\``;
  if (input.label) return `\`<${input.label}>\``;
  const flat = oneLine(input.text).replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const chars = Array.from(flat);
  return `「${chars.slice(0, 40).join('')}${chars.length > 40 ? '…' : ''}」`;
}

function counts(map) {
  return Object.entries(map).sort(([a], [b]) => a.localeCompare(b));
}

// Group names like "nisaba:cold-read" by the plugin before the colon.
function byPlugin(map, indent = '  ') {
  const groups = new Map();
  for (const [name, n] of counts(map)) {
    const plugin = name.replace(/^\//, '').includes(':') ? name.replace(/^\//, '').split(':')[0] : null;
    const key = plugin ? `\`${plugin}\` 플러그인` : '플러그인 없음';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(`\`${name}\` ${n}회`);
  }
  return [...groups].map(([key, names]) => `${indent}- ${key}: ${names.join(', ')}`);
}

function ranges(numbers) {
  const parts = [];
  for (const n of numbers) {
    const last = parts[parts.length - 1];
    if (last && last[1] === n - 1) last[1] = n;
    else parts.push([n, n]);
  }
  return parts.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(', ');
}

function renderLog(state, checked) {
  const { extract: ex, subagents: sub, installedGuide } = state;
  const lines = [];
  const push = (...more) => lines.push(...more);

  // Which guide judged which answers, and which delivered guides go to the appendix.
  const appendix = [];
  const sources = [];
  for (const answer of ex.answers) {
    const delivered = ex.inputs[answer.input].guide;
    let label;
    if (!delivered) label = '지금 설치된 지침(이 답변 전에 본 대화에 전달된 지침 전체가 없다)';
    else if (delivered === installedGuide) label = '세션에 전달된 지침(지금 설치된 지침과 같다)';
    else {
      let k = appendix.findIndex((a) => a.guide === delivered);
      if (k < 0) {
        k = appendix.length;
        appendix.push({ guide: delivered, answers: [] });
      }
      appendix[k].answers.push(answer.n);
      label = `세션에 전달된 지침(지금 설치된 지침과 다르다. 부록 ${k + 1})`;
    }
    const last = sources[sources.length - 1];
    if (last && last.label === label) last.answers.push(answer.n);
    else sources.push({ label, answers: [answer.n] });
  }

  const noRecordQuestions = ex.hasLuculentRecords
    ? ex.inputs.filter((i) => i.kind === '질문' && !i.record).length : 0;
  push('# Luculent 답변별 지침 점검 로그', '');
  push(`- 세션 시작: ${ex.startedAt === null ? '알 수 없음' : day(ex.startedAt)}`);
  push(`- 프로젝트 폴더: ${ex.cwd ? `\`${ex.cwd}\`` : '알 수 없음'}`);
  push(`- 첫 질문: ${ex.firstQuestion ? preview({ kind: '질문', label: '', text: ex.firstQuestion }) : '없음'}`);
  push(`- 답변 수: ${ex.answers.length}개`);
  if (state.current) push('- 대상: 지금 세션. 마지막 `/luculent` 입력과 그 뒤는 뺐다.');
  if (sources.length) {
    push('- 판정에 쓴 지침:');
    for (const s of sources) push(`  - 답변 ${ranges(s.answers)}: ${s.label}`);
  }
  push('- 판정의 한계: 판정 에이전트는 답변마다 입력과 최종 답변만 본다. 앞선 대화를 알아야 하는 항목(예: 사용자가 거절한 방법을 다시 제안하지 않는다)은 판정하지 못한다. 진행 메시지는 언어만 분류하고 판정하지 않는다. 판정 에이전트도 모델이므로 판정이 틀릴 수 있다.');
  push('- `evals/luculent_metrics.py`와 수가 다를 수 있다: 이 로그는 작업 중 보낸 메시지와 백그라운드 작업 완료 알림도 입력으로 보고, 대화 압축 요약 줄과 중단 표시 줄(`[Request interrupted by user`)은 질문으로 보지 않는다.');
  push('- Luculent 훅 실패는 `Luculent:`로 시작하는 알림과, Luculent 훅 명령이 기록에 남은 비차단 오류만 센다.');
  if (!ex.hasLuculentRecords) {
    push('- 이 세션에는 Luculent 지침 전달 기록이 없다. 지침을 끈 경우, 플러그인이 꺼진 경우, Luculent를 설치하기 전의 세션이 여기에 든다.');
  }
  const checks = [];
  if (ex.unattachedRecords) checks.push(`어느 입력에도 연결되지 않은 \`UserPromptSubmit\` 기록 ${ex.unattachedRecords}개`);
  if (ex.multiRecordInputs) checks.push(`\`UserPromptSubmit\` 기록이 둘 이상 연결된 입력 ${ex.multiRecordInputs}개`);
  if (noRecordQuestions) checks.push(`「기록 없음」인 질문 ${noRecordQuestions}개`);
  if (checks.length) {
    push(`- 위치 규칙이 틀렸을 수 있는 곳: ${checks.join(', ')}. 입력 두 개가 \`assistant\` 줄 없이 이어지면 앞 입력 때문에 생긴 기록이 뒤 입력에 연결될 수 있다. Luculent를 설치하기 전의 질문도 「기록 없음」이 된다.`);
  }
  if (ex.malformedLines) push(`- 읽지 못한 줄: ${ex.malformedLines}개. 기록 중인 세션의 마지막 줄이 잘렸을 수 있다.`);
  push('', '## 답변별 기록', '');

  let violationTotal = 0;
  let notFoundTotal = 0;
  let unjudged = 0;
  const perItem = new Map();
  let unknownItems = 0;
  const finalLanguages = { ko: 0, en: 0, none: 0 };
  if (!ex.answers.length) push('답변이 없다.', '');
  for (const answer of ex.answers) {
    const input = ex.inputs[answer.input];
    push(`### ${answer.n}. ${within(input.at, ex.startedAt)} ${input.kind} ${preview(input)}`, '');
    const record = input.record === 'p1' ? '첫 문단'
      : input.record === 'fail' ? `실패(${oneLine(input.recordMessage)})` : '기록 없음';
    push(`- 이 입력에 \`UserPromptSubmit\` 훅이 보낸 지침: ${record}`);
    const start = input.lastStart;
    push(`- 본 대화에 지침 전체가 마지막으로 들어온 때: ${!start ? '없음' : `${within(start.at, ex.startedAt)}${start.kind === 'fail' ? ' 실패' : ''}`}`);
    if (Object.keys(answer.skills).length) {
      push(`- Claude가 실행한 스킬: ${counts(answer.skills).map(([k, n]) => `\`${k}\` ${n}회`).join(', ')}`);
    }
    if (Object.keys(answer.agents).length) {
      push(`- Claude가 실행한 에이전트: ${counts(answer.agents).map(([k, n]) => `\`${k}\` ${n}회`).join(', ')}`);
    }
    const p = answer.progress;
    const progressCount = p.ko + p.en + p.none;
    push(`- 진행 메시지: ${progressCount ? `${progressCount}개 (한국어 ${p.ko}개, 영어 ${p.en}개, 분류 안 됨 ${p.none}개)` : '없음'}`);
    const language = answer.finalLanguage ?? 'none';
    finalLanguages[language] += 1;
    push(`- 최종 답변 언어: ${LANGUAGE[language]}`);
    const result = checked[answer.n];
    if (!result) {
      unjudged += 1;
      push('- 지침 점검: 판정 결과 없음(판정 에이전트가 이 답변을 돌려주지 않았다)');
    } else if (!result.violations.length) {
      push('- 지침 점검: 어긴 곳 없음');
    } else {
      push('- 지침 점검:');
      for (const v of result.violations) {
        push(`  - ${violationLine(v)}`);
        violationTotal += 1;
        if (v.item) perItem.set(v.item, (perItem.get(v.item) ?? 0) + 1);
        else unknownItems += 1;
      }
    }
    if (result && result.notFound.length) {
      push(`- 판정 에이전트가 낸 문장 가운데 답변에서 찾지 못한 것: ${result.notFound.length}개`);
      for (const v of result.notFound) push(`  - ${notFoundLine(v)}`);
      notFoundTotal += result.notFound.length;
    }
    push('', '<details><summary>최종 답변 원문</summary>', '', fence(answer.final), '', '</details>', '');
  }

  push('## 세션 합계', '');
  push(`- \`SessionStart\` 기록: 지침 전체 ${ex.sessionStart.full}회, 실패 ${ex.sessionStart.fail}회`);
  push('- 입력 종류별 `UserPromptSubmit` 기록:', '');
  push('| 입력 종류 | 전체 | 첫 문단 | 실패 | 기록 없음 |', '| --- | --- | --- | --- | --- |');
  const kinds = [...new Set(ex.inputs.map((i) => i.kind))];
  for (const kind of kinds) {
    const of = ex.inputs.filter((i) => i.kind === kind);
    const n = (r) => of.filter((i) => i.record === r).length;
    push(`| ${kind} | ${of.length} | ${n('p1')} | ${n('fail')} | ${n(null)} |`);
  }
  if (!kinds.length) push('| (입력 없음) | 0 | 0 | 0 | 0 |');
  push('');
  const failures = new Map();
  for (const f of [...ex.hookFailures, ...sub.failures]) failures.set(f.message, (failures.get(f.message) ?? 0) + 1);
  if (failures.size) {
    push(`- Luculent 훅 실패: ${[...failures.values()].reduce((a, b) => a + b, 0)}회`);
    for (const [message, n] of failures) push(`  - \`${oneLine(message)}\` ${n}회`);
  } else {
    push('- Luculent 훅 실패: 없음');
  }
  push(`- 최종 답변 언어: 한국어 ${finalLanguages.ko}개, 영어 ${finalLanguages.en}개, 분류 안 됨 ${finalLanguages.none}개`);
  push(`- 지침을 어긴 곳: ${violationTotal}곳`);
  for (const [item, n] of [...perItem].sort((a, b) => b[1] - a[1])) push(`  - 「${item}」 항목: ${n}곳`);
  if (unknownItems) push(`  - 항목을 알 수 없는 지적: ${unknownItems}곳`);
  push(`- 판정 에이전트가 낸 문장 가운데 답변에서 찾지 못한 것: ${notFoundTotal}개`);
  if (unjudged) push(`- 판정 결과가 없는 답변: ${unjudged}개`);
  const listing = (title, map) => {
    if (!Object.keys(map).length) push(`- ${title}: 없음`);
    else push(`- ${title}:`, ...byPlugin(map));
  };
  listing('Claude가 실행한 스킬', ex.skills);
  listing('Claude가 실행한 에이전트', ex.agents);
  listing('사용자가 입력한 명령', ex.commands);
  push(`- 하위 에이전트: 지침 전체를 받은 횟수 ${sub.full}회, 실패 ${sub.fail}회`);
  if (Object.keys(sub.skills).length) push('  - 하위 에이전트가 실행한 스킬:', ...byPlugin(sub.skills, '    '));
  if (Object.keys(sub.agents).length) push('  - 하위 에이전트가 실행한 에이전트:', ...byPlugin(sub.agents, '    '));

  if (appendix.length) {
    push('', '## 부록', '');
    appendix.forEach((a, k) => {
      push(`### 부록 ${k + 1}. 세션에 전달된 지침(답변 ${ranges(a.answers)}의 판정 기준)`, '', fence(a.guide), '');
    });
  }

  const summary = {
    answers: ex.answers.length,
    violations: violationTotal,
    notFound: notFoundTotal,
    unjudged,
    finalLanguages,
    hookFailures: [...failures].map(([message, count]) => ({ message, count })),
    noLuculentRecords: !ex.hasLuculentRecords,
  };
  return { text: `${lines.join('\n').replace(/\n{3,}/g, '\n\n').trimEnd()}\n`, summary };
}

module.exports = { parseVerdicts, checkVerdicts, renderLog, fence };
