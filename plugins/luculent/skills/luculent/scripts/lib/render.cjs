// Apply the judge's fixes to the final answer and write the correction log.
const { guideItems } = require('./guide.cjs');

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
const isText = (value) => typeof value === 'string';

// Returns null when `raw` is not the JSON array of fixes the judge must return.
function parseFixes(raw) {
  let text = String(raw).trim();
  const fenced = text.match(/^```[\w-]*[ \t]*\r?\n([\s\S]*?)\r?\n?```$/);
  if (fenced) text = fenced[1].trim();
  let value;
  try {
    value = JSON.parse(text);
  } catch {
    return null;
  }
  if (!Array.isArray(value)) return null;
  const valid = value.every((f) => f && typeof f === 'object' && isText(f.quote) && isText(f.fix)
    && Array.isArray(f.violations) && f.violations.length > 0
    && f.violations.every((v) => v && typeof v === 'object'));
  return valid ? value : null;
}

// Where `quote` occurs in `text`, any run of whitespace in the quote matching any run in the text.
function occurrences(text, quote) {
  const words = quote.normalize('NFC').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const pattern = new RegExp(words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+'), 'gu');
  return [...text.matchAll(pattern)].map((m) => ({ start: m.index, end: m.index + m[0].length }));
}

// Why a fix is not applied, in the order the design's section 6.4 checks the cases.
const WHY = {
  notFound: '답변에서 찾지 못함',
  repeated: '답변에 두 번 이상 나옴',
  empty: '고친 문장 없음',
  same: '고친 문장이 원래 문장과 같음',
  overlap: '다른 고친 곳과 겹침',
};

// Apply the fixes in the judge's order. Only the quoted characters change; everything else stays.
function applyFixes(final, fixes, guide) {
  const phrases = guideItems(guide).map((item) => item.phrase);
  const guideText = normalize(guide);
  const text = String(final).normalize('NFC');
  const applied = [];
  const skipped = [];
  const spans = [];
  for (const f of fixes) {
    const violations = f.violations.map((v) => ({
      item: isText(v.item) && phrases.includes(v.item.trim()) ? v.item.trim() : null,
      rule: isText(v.rule) && normalize(v.rule) && guideText.includes(normalize(v.rule)) ? oneLine(v.rule) : null,
      reason: oneLine(v.reason),
    }));
    const entry = { quote: oneLine(f.quote), fix: f.fix.trim(), violations };
    const found = occurrences(text, f.quote);
    let why = null;
    if (!found.length) why = 'notFound';
    else if (found.length > 1) why = 'repeated';
    else if (!entry.fix) why = 'empty';
    else if (normalize(entry.fix) === normalize(f.quote)) why = 'same';
    else if (spans.some((s) => found[0].start < s.end && s.start < found[0].end)) why = 'overlap';
    if (why) {
      skipped.push({ ...entry, why });
      continue;
    }
    spans.push({ ...found[0], fix: entry.fix });
    applied.push(entry);
  }
  let corrected = null;
  if (spans.length) {
    corrected = '';
    let at = 0;
    for (const s of [...spans].sort((a, b) => a.start - b.start)) {
      corrected += text.slice(at, s.start) + s.fix;
      at = s.end;
    }
    corrected += text.slice(at);
  }
  return { corrected, applied, skipped };
}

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

// The rule sentence says what was broken. An item's first phrase is only where the item starts, so
// written as its label it reads as a different rule; it is shown only when the sentence is missing.
function violationLine(v) {
  let head = '항목을 알 수 없는 지적';
  if (v.rule) head = `「${v.rule}」`;
  else if (v.item) head = `첫 구절이 「${v.item}」인 항목`;
  return `- 어긴 지침: ${head} — ${v.reason}`;
}

// state: what prepare saved (session start, project folder, the target input and answer, the guide used).
function renderLog(state, outcome) {
  const { input, answer } = state;
  const lines = [];
  const push = (...more) => lines.push(...more);
  const record = input.record === 'p1' ? '첫 문단'
    : input.record === 'fail' ? `실패(${oneLine(input.recordMessage)})` : '기록 없음';
  const start = input.lastStart;
  let source;
  if (!input.guide) source = '지금 설치된 지침(이 답변 전에 본 대화에 전달된 지침 전체가 없다)';
  else if (input.guide === state.installedGuide) source = '세션에 전달된 지침(지금 설치된 지침과 같다)';
  else source = '세션에 전달된 지침(지금 설치된 지침과 다르다. 부록)';

  push('# Luculent 교정 로그', '');
  push(`- 세션 시작: ${state.startedAt === null ? '알 수 없음' : day(state.startedAt)}`);
  push(`- 프로젝트 폴더: ${state.cwd ? `\`${state.cwd}\`` : '알 수 없음'}`);
  push(`- 입력: ${within(input.at, state.startedAt)} ${input.kind} ${preview(input)}`);
  push(answer.draft ? '- 고친 답변: 이 입력에 대한 답변 초안(Claude가 답변을 보이기 전에 검사했다)'
    : `- 고친 답변: 세션의 답변 ${state.answers}개 가운데 ${answer.n}번째`);
  push(`- 이 입력에 \`UserPromptSubmit\` 훅이 보낸 지침: ${record}`);
  push(`- 본 대화에 지침 전체가 마지막으로 들어온 때: ${!start ? '없음' : `${within(start.at, state.startedAt)}${start.kind === 'fail' ? ' 실패' : ''}`}`);
  push(`- 판정에 쓴 지침: ${source}`);
  push(`- 고친 곳: ${outcome.applied.length ? `${outcome.applied.length}곳` : '없음'}`);
  if (outcome.skipped.length) push(`- 적용하지 않은 고침: ${outcome.skipped.length}개`);
  const failures = state.hookFailures;
  if (failures.length) {
    push(`- 이 세션의 Luculent 훅 실패: ${failures.reduce((sum, f) => sum + f.count, 0)}회`);
    for (const f of failures) push(`  - \`${oneLine(f.message)}\` ${f.count}회`);
  } else {
    push('- 이 세션의 Luculent 훅 실패: 없음');
  }
  if (state.noLuculentRecords) {
    push('- 이 세션에는 Luculent 지침 전달 기록이 없다. 지침을 끈 경우, 플러그인이 꺼진 경우, Luculent를 설치하기 전의 세션이 여기에 든다.');
  }
  push('- 판정의 한계: 판정 에이전트는 이 답변의 입력과 최종 답변만 본다. 앞선 대화를 알아야 하는 항목(예: 사용자가 거절한 방법을 다시 제안하지 않는다)은 판정하지 못한다. 진행 메시지는 판정하지 않는다. 판정 에이전트도 모델이므로 판정과 고친 문장이 틀릴 수 있다. 스크립트는 원래 문장이 답변에 한 번 있는지만 확인한다.');

  if (outcome.applied.length) {
    push('', '## 고친 곳', '');
    outcome.applied.forEach((f, i) => {
      push(`### 고친 곳 ${i + 1}`, '');
      push(`- 원래 문장: 「${f.quote}」`, `- 고친 문장: 「${oneLine(f.fix)}」`, ...f.violations.map(violationLine), '');
    });
  }
  if (outcome.skipped.length) {
    push('', '## 적용하지 않은 고침', '');
    outcome.skipped.forEach((f, i) => {
      push(`### 적용하지 않은 고침 ${i + 1} (${WHY[f.why]})`, '');
      // A quote the answer does not contain must not look like answer text.
      push(f.why === 'notFound' ? `- 판정 에이전트가 낸 원래 문장: ${f.quote || '(빈 문장)'}` : `- 원래 문장: 「${f.quote}」`);
      push(f.fix ? `- 고친 문장: 「${oneLine(f.fix)}」` : '- 고친 문장: 없음', ...f.violations.map(violationLine), '');
    });
  }

  // The file name carries only the time, so the whole input is written here.
  push('', '## 입력 원문', '', fence(input.text), '');
  push('', '## 답변 원문', '');
  if (outcome.corrected !== null) {
    push('<details><summary>고친 답변</summary>', '', fence(outcome.corrected), '', '</details>', '');
  }
  push('<details><summary>원래 최종 답변</summary>', '', fence(answer.final), '', '</details>', '');
  if (input.guide && input.guide !== state.installedGuide) {
    push('## 부록. 판정에 쓴 지침', '', '세션에 전달된 지침 전체다. 지금 설치된 지침과 다르다.', '', fence(input.guide), '');
  }
  return `${lines.join('\n').replace(/\n{3,}/g, '\n\n').trimEnd()}\n`;
}

module.exports = { parseFixes, applyFixes, renderLog, fence, preview };
