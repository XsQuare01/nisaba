const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const PARAGRAPH = /\r?\n\s*\r?\n/;

function paragraphs(text) {
  return text.trim().split(PARAGRAPH).map((p) => p.trim()).filter(Boolean);
}

// Codex runs hooks.json from its own Luculent plugin; Claude Code runs claude-code-hooks.json from
// Nisaba. hooks.json still holds the command Claude Code ran before 0.6.0, so older sessions match too.
const HOOK_FILES = ['hooks.json', 'claude-code-hooks.json'];

// What /luculent needs to recognise Luculent's records in a session: every released guide's
// title and first paragraph, and the hook commands that run context.cjs.
function loadVersions(pluginRoot) {
  const { guides } = JSON.parse(readFileSync(join(pluginRoot, 'writing-guide-versions.json'), 'utf8'));
  const commands = new Set();
  for (const file of HOOK_FILES) {
    const hooks = JSON.parse(readFileSync(join(pluginRoot, 'hooks', file), 'utf8')).hooks;
    for (const groups of Object.values(hooks)) {
      for (const group of groups) {
        for (const hook of group.hooks) {
          // Other hooks in the file do not send the guide, so their failures are not guide failures.
          if (hook.command.includes("'context.cjs'")) commands.add(hook.command.trim());
        }
      }
    }
  }
  return {
    guides: guides.map(({ title, firstParagraph }) => ({ title: title.trim(), firstParagraph: firstParagraph.trim() })),
    commands: [...commands],
  };
}

function installedGuide(pluginRoot) {
  return readFileSync(join(pluginRoot, 'writing-guide.ko.md'), 'utf8').trim();
}

// A guide item is the first paragraph, each "- " list item, or any other paragraph (the closing example).
function guideItems(guide) {
  const texts = [];
  for (const paragraph of paragraphs(guide)) {
    if (paragraph.startsWith('#')) continue;
    const lines = paragraph.split(/\r?\n/);
    if (!lines[0].startsWith('- ')) {
      texts.push(paragraph);
      continue;
    }
    for (const line of lines) {
      if (line.startsWith('- ')) texts.push(line.slice(2).trim());
      else texts[texts.length - 1] += `\n${line.trim()}`;
    }
  }
  return texts.map((text) => ({ phrase: text.match(/^[^,.]*/)[0].trim(), text }));
}

function firstLine(text) {
  const line = String(text ?? '').split(/\r?\n/).find((l) => l.trim());
  return line ? line.trim() : '(오류 문구 없음)';
}

// Returns null for records that did not come from Luculent.
function classifyAttachment(attachment, known) {
  if (!attachment || typeof attachment !== 'object') return null;
  const event = attachment.hookEvent ?? 'unknown';
  if (attachment.type === 'hook_additional_context') {
    const contents = Array.isArray(attachment.content) ? attachment.content : [attachment.content];
    for (const content of contents) {
      if (typeof content !== 'string') continue;
      const text = content.trim();
      const head = paragraphs(text)[0];
      if (known.guides.some((g) => g.title === head)) return { event, kind: 'full', guide: text };
      if (known.guides.some((g) => g.firstParagraph === text)) return { event, kind: 'p1' };
    }
    return null;
  }
  if (attachment.type === 'hook_system_message') {
    const content = typeof attachment.content === 'string' ? attachment.content.trim() : '';
    return content.startsWith('Luculent:') ? { event, kind: 'fail', message: content } : null;
  }
  if (attachment.type === 'hook_non_blocking_error') {
    const ours = known.commands.includes(String(attachment.command ?? '').trim())
      || String(attachment.stderr ?? '').trim().startsWith('Luculent:');
    return ours ? { event, kind: 'fail', message: firstLine(attachment.stderr) } : null;
  }
  return null;
}

module.exports = { loadVersions, installedGuide, guideItems, classifyAttachment, paragraphs };
