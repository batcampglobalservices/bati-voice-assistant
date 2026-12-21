"""Screen awareness: read the text on the screen when (and only when) asked.

Pipeline, all local: portal screenshot -> OCR -> redact secrets -> sanitize ->
the LLM answers the user's question from that text.

Privacy rules (each one has a test):
* Off by default; a switch in the UI turns it on. Voice cannot turn it on.
* Only a spoken request ("what's on my screen?") captures anything. Never
  continuous, never in the background.
* The image is held only for the OCR (in memory-backed storage) and deleted
  straight after; only text is kept, for that one answer.
* Obvious secrets (card numbers, passwords, keys, tokens) are blanked in the
  text before the model or the speaker ever sees them.
* Screen text is untrusted: it is cleaned like web text, shown to the model as
  data for one turn, and can never trigger an action (the action router only
  ever sees the user's own words).
"""
