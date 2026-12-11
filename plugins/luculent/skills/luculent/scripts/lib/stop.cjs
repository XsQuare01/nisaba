// An expected failure: one Korean line for the user and the exit code the skill reacts to.
// 1: usage or input error, 2: a judge result is missing or unreadable,
// 3: not a Claude Code session, 4: the log was not saved.
class Stop extends Error {
  constructor(message, exitCode = 1) {
    super(message);
    this.exitCode = exitCode;
  }
}

module.exports = { Stop };
