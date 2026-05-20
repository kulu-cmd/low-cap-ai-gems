---
name: senior-helper
description: Delegates hard engineering decisions to a senior Opus developer. Use when you hit a task tagged [DELEGATE], encounter a TODO(opus) comment, need to design heuristics or detection logic, write LLM prompts that will run in production, or reason about adversarial edge cases. Invoke by running skills/senior-helper/senior_helper.py with the task, a session ID, and optional context files. Opus streams its reasoning and implementation back in real time. Use --interactive for back-and-forth on complex problems. Never attempt heuristic thresholds, insider detection logic, or Claude API prompt design without delegating first.
---

# SKILL: senior-helper

## What This Is

A delegation protocol for escalating hard engineering decisions to a senior Opus-4 developer. When you (Sonnet) hit a task that requires genuine architectural reasoning, heuristic design, adversarial thinking, or ambiguous judgment calls — you don't guess. You invoke this skill.

This skill uses the Anthropic API to start a direct conversation with claude-opus-4-5 (the senior dev). The conversation is turn-based: you brief it, it responds, you can follow up, it responds again. When you're satisfied, you close the session and apply its output.

## When To Invoke

Invoke this skill when you encounter any of the following:

- A task tagged `[OPUS]` in the project prompt
- A `TODO(opus): ...` comment in existing code
- A task described as "hardest problem", "known fragility", or "requires reasoning about adversarial behavior" in CLAUDE.md
- You find yourself about to write a heuristic (detection logic, scoring logic, classification logic) and you're not confident the edge cases are covered
- You're writing a prompt that will be sent to an LLM as part of the pipeline — prompt engineering requires careful thought
- You've written something and it feels like it could fail in non-obvious ways under real data

Do not invoke for: scaffolding, CRUD, config setup, formatting, arithmetic implementations that exactly match a spec, or any task where you know the answer.

## How To Invoke

### Step 1: Gather context

Before calling the senior helper, collect:
1. The specific task description (be precise — what needs to be built/decided)
2. The relevant section of CLAUDE.md (paste the agent spec or fragility note)
3. Any code you've already written that the senior dev needs to understand
4. The specific question or blocker — what decision or implementation do you need from them?

### Step 2: Run the delegation script

```bash
python skills/senior-helper/senior_helper.py \
  --task "Brief description of task" \
  --context-file path/to/relevant/code.py \  # optional, can pass multiple
  --session-id "screener-accumulation-detection"  # unique name for this delegation
```

Or for interactive multi-turn mode (recommended for complex problems):

```bash
python skills/senior-helper/senior_helper.py \
  --task "Brief description of task" \
  --interactive \
  --session-id "onchain-insider-detection"
```

### Step 3: Read the output

The script writes conversation turns to `skills/senior-helper/sessions/{session-id}.md`.

After each Opus response, you can:
- Accept the output and apply it to your code
- Ask a follow-up question by running the script again with `--follow-up "your question"` and the same `--session-id`
- Close the session if you have what you need

### Step 4: Apply and document

After closing the session:
1. Apply the implementation or decision from Opus
2. Replace the `TODO(opus): ...` comment with `# DELEGATED(opus): resolved — see skills/senior-helper/sessions/{session-id}.md`
3. Continue your build

## Conversation Protocol

When briefing the senior dev, always include:

```
CONTEXT: [What this project is and where this code fits in the pipeline]
TASK: [Exactly what you need implemented or decided]
CONSTRAINTS: [From CLAUDE.md — relevant rules, data structures, APIs available]
QUESTION: [The specific thing you need answered or built]
```

The senior dev will respond with reasoning + implementation. If the implementation is long, it will be written to a separate file. Check the session file for the full output.

## What The Senior Dev Knows

The system prompt for the senior developer includes the full CLAUDE.md. It knows:
- The full project architecture
- All coding discipline rules
- Python async conventions for this project
- The known fragilities and why they exist
- That it should push back if your framing of the problem is wrong

It does not automatically know: what code you've already written (you must pass it via `--context-file`), what other delegation sessions have produced (sessions are independent unless you pass prior session output as context).

## Example Invocations

**Accumulation detection heuristic:**
```bash
python skills/senior-helper/senior_helper.py \
  --task "Design accumulation detection function for micro-cap Base tokens using DexScreener price change proxies and GeckoTerminal OHLCV. Needs to be a swappable isolated function." \
  --context-file agents/screener.py \
  --session-id "accumulation-detection"
```

**Insider detection logic:**
```bash
python skills/senior-helper/senior_helper.py \
  --task "Implement 1-hop funding source tracing and same-block buy detection for insider/bundle identification. Basescan API available. Need clear thresholds for flagging." \
  --context-file agents/onchain.py \
  --session-id "insider-detection" \
  --interactive
```

**Claude API prompt design:**
```bash
python skills/senior-helper/senior_helper.py \
  --task "Write the Claude API prompt for token category classification and the research synthesis prompt. Must distinguish genuine AI projects from buzzword meme coins." \
  --session-id "claude-prompts"
```
