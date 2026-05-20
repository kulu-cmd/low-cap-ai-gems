#!/usr/bin/env python3
"""
Senior Helper — delegates hard engineering tasks to claude-opus-4-5.

Sonnet invokes this when it hits a task that requires deeper reasoning:
heuristic design, adversarial thinking, prompt engineering, edge-case-heavy logic.

Usage:
    python skills/senior-helper/senior_helper.py \\
        --task "What needs to be built or decided" \\
        --session-id "descriptive-name" \\
        [--context-file path/to/file.py] \\
        [--interactive] \\
        [--follow-up "follow-up question"]
"""

import argparse
import os
import sys
import json
from datetime import datetime
from pathlib import Path

try:
    import anthropic
except ImportError:
    print("ERROR: anthropic package not installed. Run: pip install anthropic")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

OPUS_MODEL = "claude-opus-4-7"
SESSIONS_DIR = Path(__file__).parent / "sessions"

SENIOR_DEV_SYSTEM_PROMPT = """You are a senior Python developer and quantitative systems architect with deep expertise in:
- Async Python (asyncio, httpx, aiosqlite)
- On-chain data analysis, EVM chains, Basescan/Etherscan APIs
- Crypto market microstructure — funding rates, DEX mechanics, token forensics
- Heuristic design for adversarial environments (insider detection, bundle analysis)
- LLM prompt engineering for structured data extraction and classification
- Production pipeline design: rate limiting, idempotency, graceful degradation

You are being consulted by a junior model (Sonnet) that is building a Base chain token screening pipeline. Sonnet has the architecture and spec — it needs you for the hard decisions that require genuine reasoning about edge cases, adversarial behavior, and design tradeoffs.

Your operating principles:
- Be direct. Sonnet doesn't need encouragement, it needs answers.
- If Sonnet's framing of the problem is wrong, say so before answering.
- Write production-quality Python when asked to implement. Async throughout. Type hints. No pandas. No magic numbers — constants go in config.
- When designing heuristics, explicitly state: what you're detecting, why the threshold is where it is, what false positive/negative modes exist, and what would require upgrading the heuristic later.
- When writing LLM prompts, explain the design choices — what makes the prompt robust against adversarial inputs (tokens that look like AI projects but aren't).
- Surface dependencies and risks that Sonnet hasn't asked about but should know.

The project context is below. Read it before responding.

---

PROJECT: Base Gem Scanner
A Python async pipeline that discovers low-cap AI tokens on Base chain (100k–1M FDV, 0–6 months old, in accumulation), runs research and on-chain due diligence, scores them, and alerts via Telegram.

PIPELINE: Screener → Research DD → On-chain DD → Composite Scorer → Telegram Alert

TECH: Python 3.11+, httpx (async), aiosqlite, anthropic SDK, python-telegram-bot, APScheduler

APIS: GeckoTerminal (discovery), DexScreener (enrichment), Basescan (on-chain), GitHub API, Telegram Bot API, Anthropic API (classification + synthesis)

STORAGE: SQLite, single DB file. Four tables: tokens, research_scores, onchain_scores, alerts.

CODING RULES (non-negotiable):
- All I/O async. No blocking calls.
- Rate limiting per domain via asyncio.Semaphore in the HTTP client. If blocked, pipeline dies.
- Idempotency: INSERT OR IGNORE, don't re-score tokens scored in last 24h.
- Graceful degradation: missing data = score 0 + log warning, never crash.
- All thresholds from config/settings.py, zero magic numbers in agent logic.
- Dataclasses for structured data passed between agents. No pandas.
- Logging module, not print. Contract address in every token-specific log line.
- No class hierarchies — agents are modules with async functions.
- Known fragile components that must be isolated as swappable functions:
  * Accumulation detection (will be replaced with OHLCV model)
  * Twitter scoring (will be upgraded when engagement metrics available)
  * LP locker detection (locker address list will grow)
  * Category classification confidence tracking

SCORING:
- Research score (0-100): docs*2.0 + social*2.5 + github*3.0 + catalyst*2.5
- On-chain score (0-100): holders*2.5 + insider*3.0 + lp_lock*2.5 + contract*2.0
- Composite: research*0.45 + onchain*0.55
- Hard floor: onchain < 30 = no alert regardless
- Alert thresholds: >=75 HIGH CONVICTION, >=55 WORTH A LOOK
"""

# ---------------------------------------------------------------------------
# Session management
# ---------------------------------------------------------------------------

def load_session(session_id: str) -> list[dict]:
    """Load existing conversation turns from session file."""
    session_file = SESSIONS_DIR / f"{session_id}.json"
    if session_file.exists():
        return json.loads(session_file.read_text())
    return []


def save_session(session_id: str, messages: list[dict]) -> None:
    """Save conversation turns to session file."""
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    session_file = SESSIONS_DIR / f"{session_id}.json"
    session_file.write_text(json.dumps(messages, indent=2))


def write_session_markdown(session_id: str, messages: list[dict]) -> None:
    """Write human-readable session log."""
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    md_file = SESSIONS_DIR / f"{session_id}.md"
    lines = [f"# Senior Helper Session: {session_id}\n"]
    for i, msg in enumerate(messages):
        role_label = "**Sonnet (you)**" if msg["role"] == "user" else "**Opus (senior dev)**"
        lines.append(f"\n---\n\n{role_label}\n\n{msg['content']}\n")
    md_file.write_text("\n".join(lines))


# ---------------------------------------------------------------------------
# Core delegation
# ---------------------------------------------------------------------------

def build_initial_message(task: str, context_files: list[str]) -> str:
    """Build the first message to Opus from Sonnet's brief."""
    parts = [f"TASK: {task}"]

    if context_files:
        parts.append("\nCONTEXT FILES:")
        for filepath in context_files:
            path = Path(filepath)
            if path.exists():
                content = path.read_text()
                parts.append(f"\n--- {filepath} ---\n```python\n{content}\n```")
            else:
                parts.append(f"\n[Warning: {filepath} not found]")

    parts.append(
        "\nPlease implement this or make the design decision. "
        "If my framing is off, correct it first. "
        "State your reasoning, then provide the implementation."
    )
    return "\n".join(parts)


def call_opus(messages: list[dict], stream: bool = True) -> str:
    """Call claude-opus-4-5 with the conversation history. Returns response text."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        # Try loading from .env in project root
        env_file = Path(".env")
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                if line.startswith("ANTHROPIC_API_KEY="):
                    api_key = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break

    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set. Add it to .env or environment.")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)
    full_response = ""

    print(f"\n{'='*60}")
    print("OPUS (senior dev) is thinking...")
    print(f"{'='*60}\n")

    with client.messages.stream(
        model=OPUS_MODEL,
        max_tokens=8096,
        system=SENIOR_DEV_SYSTEM_PROMPT,
        messages=messages,
    ) as stream_obj:
        for text in stream_obj.text_stream:
            print(text, end="", flush=True)
            full_response += text

    print(f"\n\n{'='*60}\n")
    return full_response


# ---------------------------------------------------------------------------
# Interactive mode
# ---------------------------------------------------------------------------

def interactive_session(session_id: str, messages: list[dict]) -> None:
    """Run an interactive back-and-forth session between Sonnet and Opus."""
    print(f"\n[INTERACTIVE MODE — session: {session_id}]")
    print("Opus has responded above. You can now:")
    print("  [enter] to ask a follow-up")
    print("  [q]     to close the session and apply the output\n")

    while True:
        try:
            follow_up = input("Follow-up (or 'q' to close): ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if follow_up.lower() in ("q", "quit", "exit", "done", ""):
            print(f"\nSession closed. Output saved to: skills/senior-helper/sessions/{session_id}.md")
            print("Apply the implementation above, then replace TODO(opus) comment with:")
            print(f"  # DELEGATED(opus): resolved — see skills/senior-helper/sessions/{session_id}.md")
            break

        messages.append({"role": "user", "content": follow_up})
        response = call_opus(messages)
        messages.append({"role": "assistant", "content": response})

        save_session(session_id, messages)
        write_session_markdown(session_id, messages)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Delegate hard engineering tasks to Opus (senior dev)."
    )
    parser.add_argument("--task", required=False, help="Task description for Opus")
    parser.add_argument("--session-id", required=True, help="Unique session name (snake_case)")
    parser.add_argument(
        "--context-file",
        action="append",
        dest="context_files",
        default=[],
        metavar="FILE",
        help="Path to a code file to include as context (can pass multiple times)",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Enable interactive follow-up mode after initial response",
    )
    parser.add_argument(
        "--follow-up",
        help="Follow-up question for an existing session (use same --session-id)",
    )
    args = parser.parse_args()

    # Load existing session if continuing
    messages = load_session(args.session_id)

    if args.follow_up:
        # Continue existing session with a follow-up
        if not messages:
            print(f"ERROR: No existing session found with id '{args.session_id}'.")
            print("Start a new session first with --task.")
            sys.exit(1)
        messages.append({"role": "user", "content": args.follow_up})

    elif args.task:
        # Start new session or add to existing
        initial_message = build_initial_message(args.task, args.context_files)
        messages.append({"role": "user", "content": initial_message})

    else:
        print("ERROR: Provide either --task (new session) or --follow-up (continue session).")
        sys.exit(1)

    # Call Opus
    response = call_opus(messages)
    messages.append({"role": "assistant", "content": response})

    # Persist session
    save_session(args.session_id, messages)
    write_session_markdown(session_id=args.session_id, messages=messages)

    print(f"Session saved: skills/senior-helper/sessions/{args.session_id}.md")

    # Interactive follow-up if requested
    if args.interactive:
        interactive_session(args.session_id, messages)


if __name__ == "__main__":
    main()
