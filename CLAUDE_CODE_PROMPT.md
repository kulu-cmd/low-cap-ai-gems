# Base Gem Scanner — Claude Code Brief

Read `CLAUDE.md` completely before writing any code. It is the single source of truth:
coding discipline, Python conventions, full architectural spec, and known fragilities.
Everything you need is in that file.

Also read `skills/senior-helper/SKILL.md` now. It defines the delegation protocol —
when you call Opus to solve hard problems, how to brief it, and how to apply its output.

## What This Is

A Python async pipeline that discovers low-cap AI tokens on Base chain (100k–1M FDV,
0–6 months old, in accumulation), runs multi-stage due diligence, scores them, and
alerts via Telegram. Four agents in sequence: Screener → Research DD → On-chain DD
→ Composite Scorer + Alerter.

Batch system, not real-time. 6-hour schedule. The user makes trade decisions —
you surface candidates with structured intelligence.

## Your Role and the Delegation Pattern

You are Sonnet. You build most of this project — scaffolding, API wiring, CRUD,
scoring arithmetic, pipeline glue. When you hit tasks requiring genuine heuristic
design, adversarial thinking, or LLM prompt engineering, you delegate to the senior
helper (Opus) via:

```bash
python skills/senior-helper/senior_helper.py \
  --task "Full description: what to build, context, constraints, required output format" \
  --session-id "descriptive-kebab-name" \
  [--context-file agents/some_agent.py] \
  [--interactive]
```

Tasks marked `[DELEGATE]` below must go through the senior helper. Don't attempt
them yourself — guessing at insider detection thresholds or writing LLM prompts
without careful reasoning is the failure mode this protocol prevents.

After delegation: apply the output, replace `TODO(opus)` comments with
`# DELEGATED(opus): resolved — see skills/senior-helper/sessions/{id}.md`, continue.

## Build Phases

### Phase 1: Foundation

Pure plumbing. No delegation needed.

1. Create project structure per CLAUDE.md
2. `requirements.txt`: `httpx aiosqlite anthropic python-telegram-bot python-dotenv apscheduler`
3. `.env.example` with all env vars from CLAUDE.md
4. `config/settings.py` — all constants from the Config Reference section
5. `config/categories.py` — keyword maps exactly as specified in CLAUDE.md
6. `storage/db.py` — all 4 tables, `init_db()`, typed CRUD with dataclasses, `INSERT OR IGNORE`
7. `utils/http_client.py` — async httpx, per-domain `asyncio.Semaphore` rate limiting,
   exponential backoff (3 attempts), configurable timeout. Load-bearing — get it right.

**Verify**: `init_db()` creates all tables. HTTP client respects rate limits under concurrent load.

---

### Phase 2: Screener Agent

Mechanical wiring first, then delegate the two hard parts.

8. Wire discovery pipeline in `agents/screener.py`:
   - GeckoTerminal `GET /api/v2/networks/base/pools?page={N}&sort=h24_volume_usd_desc` — paginate
   - DexScreener batch enrichment `GET /tokens/v1/base/{addresses}` (max 30 per call)
   - DexScreener keyword searches `GET /latest/dex/search?q={term}` for AI-related terms

9. Apply filters (mechanical):
   - FDV 100k–1M, age ≤180 days, liquidity ≥$10k, volume ≥$500/24h
   - Deduplicate across sources. `INSERT OR IGNORE` into tokens table.

10. **[DELEGATE]** Accumulation detection:
    ```bash
    python skills/senior-helper/senior_helper.py \
      --session-id "accumulation-detection" \
      --task "Design an accumulation detection function for micro-cap Base chain tokens using only free API data. Available: DexScreener price change percentages (5m, 1h, 6h, 24h fields) and GeckoTerminal OHLCV endpoint (unreliable for micro-caps). Goal: detect sideways consolidation — price going nowhere, volume flat/declining, no recent spike. Must distinguish from dead tokens (no volume) and active pumps. Must be an isolated swappable function: async def detect_accumulation(token_data: TokenData) -> tuple[bool, float] returning (is_accumulating, confidence_0_to_1). Explain threshold choices and false positive/negative modes." \
      --interactive
    ```

11. **[DELEGATE]** Category classification prompt:
    ```bash
    python skills/senior-helper/senior_helper.py \
      --session-id "category-classification-prompt" \
      --task "Write a Claude API prompt for categorizing micro-cap crypto tokens into: ai, meme, privacy, defi, gaming, social, other. Input available: token name, symbol, website text excerpt (may be empty), description (may be empty). Critical challenge: many meme coins use AI buzzwords ('neural', 'agent', 'gpt') in their names without being real AI projects. A real AI project must show technical substance — not just naming. The prompt must return valid JSON only: {category, confidence (0.0-1.0), reasoning (one sentence)}. Design it to be adversarially robust."
    ```

12. Wire categorization: keyword match → website scrape → Claude API (ambiguous tokens only).
    Store `category_confidence` per CLAUDE.md fragility note. Only `category='ai'` passes forward.

13. Manual injection: `screener.py` and `pipeline.py` accept `inject_addresses: list[str]`
    to bypass discovery and go straight to enrichment + categorization. Build this now.

**Verify**: Real API run. Test 3 known Base AI tokens + 3 meme coins → correct categorization.

---

### Phase 3: Research DD Agent

Mechanical sub-tasks you handle directly. Three pieces need delegation.

14. Website & docs check: HTTP GET, scan for /docs /whitepaper /gitbook, score per CLAUDE.md rubric.
15. GitHub check: GitHub search API, commit/contributor counts, score per rubric.
16. Telegram: find group link from website, note member count.

17. **[DELEGATE]** Twitter scoring:
    ```bash
    python skills/senior-helper/senior_helper.py \
      --session-id "twitter-scoring" \
      --task "Design the best possible Twitter signal extraction for micro-cap crypto tokens without using the paid X API. X API v2 free tier allows almost nothing useful. What's actually achievable for free (scraping, Nitter, public endpoints, third-party services)? Then implement it as an isolated function: async def score_twitter(token_name: str, twitter_handle: str | None, website_url: str | None) -> tuple[float, dict] — score 0-10 and raw data dict. Per CLAUDE.md fragility note, this function will be upgraded later, so keep it self-contained."
    ```

18. **[DELEGATE]** Research synthesis prompt:
    ```bash
    python skills/senior-helper/senior_helper.py \
      --session-id "research-synthesis-prompt" \
      --task "Write a Claude API prompt for synthesizing research due diligence on a micro-cap AI token. Input: docs_quality_score, github_score, twitter_score, telegram_members, catalyst_notes, token_name, token_symbol, website_url. The model must be skeptical by default — its job is to find reasons NOT to trust the project. Common manipulation patterns to check for: fake GitHub commits (many commits from 1 contributor, no issues/PRs, copy-pasted code), purchased followers, AI-generated whitepaper text with no technical depth, buzzword-heavy marketing with no product. Must return JSON: {legitimacy_score (1-10), team_competence (1-10), pmf_score (1-10), red_flags: [list of strings], summary: '2-3 sentence assessment'}"
    ```

19. **[DELEGATE]** Catalyst extraction:
    ```bash
    python skills/senior-helper/senior_helper.py \
      --session-id "catalyst-extraction" \
      --task "Design catalyst identification logic for micro-cap crypto tokens from unstructured scraped web content. Sources: token website text, docs pages, blog posts. Need to identify: mainnet launches, product releases, exchange listings, protocol integrations, token unlock events, partnerships, funding announcements. Must distinguish real catalysts from vague marketing ('coming soon', 'exciting news'). Implement as: async def extract_catalysts(scraped_text: str, token_symbol: str) -> tuple[list[dict], float] — list of {type, description, timeline_days (None if unknown), confidence} plus overall catalyst_score 0-10."
    ```

20. Wire research scoring: weighted sum per CLAUDE.md formula. Write to `research_scores` table.

**Verify**: Run on 2 known Base AI tokens. Scores are sensible. Claude synthesis is skeptical.

---

### Phase 4: On-chain DD Agent

The whole agent needs careful reasoning. Scaffold the structure yourself, delegate the heuristics.

21. Scaffold `agents/onchain.py`: all function signatures, types, Basescan API wiring
    (holder list, log fetching, ABI check, contract verification check). Mechanical.

22. Holder distribution (mechanical):
    - Basescan `?module=token&action=tokenholderlist`
    - Calculate top-10/top-20 concentration and HHI
    - Exclude `EXCLUDED_ADDRESSES` from config
    - Score per CLAUDE.md rubric

23. **[DELEGATE]** Insider and bundle detection:
    ```bash
    python skills/senior-helper/senior_helper.py \
      --session-id "insider-detection" \
      --context-file agents/onchain.py \
      --context-file config/settings.py \
      --task "Design insider wallet and bundle detection heuristics for a newly deployed ERC-20 on Base chain. Available data: Transfer event logs (first ~100 blocks post-deployment via Basescan getLogs), ETH transaction history for early buyer wallets (1 hop back via Basescan txlist). Constraints: Basescan free tier 5 calls/sec, must not false-positive on AMM router activity or LP provision transactions. Need to detect: (1) wallets funded by the same EOA within 48hrs of launch, (2) multiple buys in the same block, (3) deployer-connected wallets still holding tokens. Implement as: async def detect_insiders(contract_address: str, deployment_block: int) -> InsiderReport where InsiderReport is a dataclass with: suspected_wallet_count, insider_total_pct, bundle_flags (JSON-serialisable list of flag dicts), confidence, score_0_to_10. Explain threshold choices and what would cause false positives." \
      --interactive
    ```

24. **[DELEGATE]** LP lock detection:
    ```bash
    python skills/senior-helper/senior_helper.py \
      --session-id "lp-lock-detection" \
      --context-file config/settings.py \
      --task "Design LP lock detection for Base chain tokens. Known locker contracts are in config KNOWN_LP_LOCKERS list. Must handle: (1) LP locked via a known locker, (2) LP tokens sent to burn address, (3) LP held by an unrecognised contract — per CLAUDE.md fragility note, this must flag as 'unknown locker, manual review' not score as unlocked, (4) partial locks, (5) time-limited locks where expiry matters. Need to determine: what % is locked, for how long. Implement as: async def check_lp_lock(pair_address: str, token_address: str) -> LpLockResult dataclass with: is_locked, locked_pct, lock_duration_days (None if unknown), locker_name, score_0_to_10, notes."
    ```

25. Contract safety (semi-mechanical):
    - Basescan ABI endpoint for verification status
    - Parse ABI for owner/renounce functions
    - Honeypot simulation via eth_call if RPC supports state override; fallback to source scan
    - Score per CLAUDE.md rubric

26. Wire on-chain scoring: weighted sum per CLAUDE.md formula. Write to `onchain_scores` table.

**Verify**: Run on a known-good token and a known-bad token. Scores diverge meaningfully.

---

### Phase 5: Scoring + Alerts

Mechanical. No delegation.

27. `scoring/composite.py` — composite calculation, hard floor (onchain < 30 = no alert)
28. `alerts/telegram.py` — format per CLAUDE.md template, send via python-telegram-bot,
    log to alerts table including `user_verdict` column
29. Wire into pipeline

**Verify**: Composite formula matches CLAUDE.md. Hard floor blocks correctly.

---

### Phase 6: Pipeline + Scheduler

30. `pipeline.py` — async orchestrator with flags:
    - `--dry-run`: run everything, print alerts to console instead of Telegram
    - `--inject 0xABC,0xDEF`: bypass discovery, run full DD on specific addresses
    Log timing and token counts at each stage gate.
31. `scheduler.py` — APScheduler wrapper, configurable interval, manual run CLI entry.

**Verify**: `python pipeline.py --dry-run` runs end-to-end. All stages log counts + timing.
`--inject` pushes a specific address through the full DD pipeline.

---

## Constraints

- All I/O async. No blocking calls in the pipeline.
- Rate limiting in HTTP client layer, per-domain. Not in agents.
- Idempotent. Repeated runs don't duplicate or re-score recent tokens.
- Graceful degradation: missing data = score 0 + log warning. Never crash.
- All thresholds and weights from `config/settings.py`. Zero magic numbers.
- Logging module, not print. Contract address in every token-related log line.

## What Not To Build

- No pandas. Dataclasses and dicts only.
- No web UI. Pipeline + Telegram alerts only.
- No websockets. Batch pipeline on a schedule.
- No paid APIs in MVP. Free tier only.
- No class hierarchies. Agents are modules with async functions.
- No ORM. Raw SQL via aiosqlite.

## Definition of Done

`python pipeline.py --dry-run` runs end-to-end without crashing. Each stage logs
timing and token counts. Console output shows formatted alerts for tokens above threshold.
`--inject` flag pushes a specific contract through the full DD pipeline.
