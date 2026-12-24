---
description: Ladder — every agent's model and effort for your Claude subscription tier, and who chose them; say what to change
allowed-tools: Bash({{PY}} ~/.claude/pa3/pa_ledger.py ladder:*)
argument-hint: [<agent> <model> <effort>]
disable-model-invocation: true
---
!`{{PY}} ~/.claude/pa3/pa_ledger.py ladder show`

Show the developer the output above as it is, in a code block. What they typed after the command: "$ARGUMENTS". If that asks for a
change, make it first with `{{PY}} ~/.claude/pa3/pa_ledger.py ladder set <agent> [--model <name>] [--effort <level>]` (`ladder clear
[<agent>]` goes back to the recommended models; `--tier pro|max|ultra` for another tier), show the new table, and say that it counts
from the next agent on. If not, end with one line: they can tell you what to change, in their own words. For experts and coders
Project Architect recommends a 5.6 model at medium (https://github.com/Druthulu/ProjectArchitect/wiki/Effort); say so once if they
choose something else, then do as they ask.
