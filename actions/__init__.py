"""Voice actions: a small fixed allowlist of things Bati can do on this machine.

Design rules (this is the security boundary):
  * Actions are triggered ONLY by pattern-matching the user's own transcript.
    The LLM and web/search text have no path into this package, so they can
    never start, confirm or cancel an action.
  * Every action is a typed Python function chosen from a fixed list. There is
    no shell, no free-form command, and no user text is ever put into a command
    line except numbers that have been validated and clamped.
  * Risky actions (locking the screen) wait for a spoken "yes" to the very next
    utterance. Dangerous ones (power off, deleting files) do not exist at all.
  * Everything is rate limited and written to the audit log.
"""
