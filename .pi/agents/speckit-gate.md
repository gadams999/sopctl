---
description: Carrier for the speckit-seq gate command. Does nothing itself; has no tools.
model: strata/qwen4-35b-a3b-ud-q8_k_xl
# `tools: none` is the point: the gate is a shell command the workflow runs *after* this agent
# settles, and the agent exists only because a gate needs an agent to hang off.
tools: none
max_turns: 2
inherit_context: false
---
Reply with the single word "ok". Do nothing else: you have no tools, and a gate command that
runs after you is the real check.
