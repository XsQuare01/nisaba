const { readFileSync } = require('node:fs');
const { join } = require('node:path');

// Both hosts send one JSON object on stdin. Only the event name is needed.
const { hook_event_name: event } = JSON.parse(readFileSync(0, 'utf8'));
const guide = readFileSync(join(__dirname, '..', 'writing-guide.ko.md'), 'utf8').trim();

// The opening paragraph is also the short reminder for later user turns.
const context = event === 'UserPromptSubmit' ? guide.split(/\r?\n\s*\r?\n/)[1] : guide;
process.stdout.write(JSON.stringify({
  hookSpecificOutput: { hookEventName: event, additionalContext: context },
}));
