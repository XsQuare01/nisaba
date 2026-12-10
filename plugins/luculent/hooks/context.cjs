const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const { hook_event_name: event, agent_type: agentType } = JSON.parse(readFileSync(0, 'utf8'));
// A first-time reader evaluates the document without the author's writing instructions.
if (agentType === 'nisaba:cold-reader' || process.env.LUCULENT_DISABLE_GUIDE === '1') return;

const guide = readFileSync(join(__dirname, '..', 'writing-guide.ko.md'), 'utf8').trim();

// The opening paragraph is also the short reminder for later user turns.
const context = event === 'UserPromptSubmit' ? guide.split(/\r?\n\s*\r?\n/)[1] : guide;
process.stdout.write(JSON.stringify({
  hookSpecificOutput: { hookEventName: event, additionalContext: context },
}));
