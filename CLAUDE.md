# CLAUDE.md — Base Gem Scanner

---

## Coding Discipline

These behavioral rules apply to every coding action in this project. They override instinct to over-build.

### Think Before Coding
- State assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them — don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### Simplicity First
- No features beyond what was asked.
- No abstractions for single-use code.
- No speculative "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

### Surgical Changes
When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.
- Every changed line should trace directly to the request.

### Goal-Driven Execution
Transform tasks into verifiable goals. For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
```

### Python Conventions for This Project
- **Python 3.11+**. Use modern syntax: `match/case` where appropriate, `type` unions with `X | None`, f-strings always.
- **Async throughout.** All I/O (HTTP, SQLite, file reads) must be async. `httpx.AsyncClient`, `aiosqlite`. No synchronous blocking calls in the pipeline.
- **Dataclasses over dicts** for structured data passed between agents. Dicts for transient/throwaway data only.
- **No pandas.** Plain dataclasses, lists, and dicts. This is a pipeline, not a notebook.
- **Type hints on all function signatures.** No `Any` unless genuinely unavoidable.
- **Logging, not print.** `logging` module throughout. Include `contract_address` in every token-specific log line. Levels: INFO (pipeline progress), DEBUG (API responses), WARNING (missing data), ERROR (failures).
- **No classes where a function suffices.** An agent can be a module with async functions — it doesn't need to be a class unless it holds meaningful state across calls.
- **Constants from config, not inline.** All thresholds, weights, API URLs live in `config/settings.py`. Zero magic numbers in agent logic.
- **Error handling pattern:** Catch specific exceptions at the point of action, log with context, return a sentinel or skip. Don't wrap entire functions in try/except.

---

## Project Identity

Multi-agent pipeline that screens Base chain low-cap tokens (100k–1M FDV) for AI projects in accumulation, runs research and on-chain due diligence, scores them, and alerts via Telegram.

## Architecture Overview

```
DexScreener API + GeckoTerminal API
              │
              ▼
      ┌───────────────┐
      │   SCREENER    │  Discover → Filter → Accumulation Check → Categorize
      │   AGENT       │  Pass AI tokens ↓
      └───────┬───────┘
              │
              ▼
      ┌───────────────┐
      │  RESEARCH DD  │  Website/Docs → Socials → GitHub → Catalysts → Claude Synthesis
      │  AGENT        │  Research Score → gate: score >= threshold passes ↓
      └───────┬───────┘
              │
              ▼
      ┌───────────────┐
      │  ON-CHAIN DD  │  Holders → Insiders/Bundles → LP Lock → Contract Safety
      │  AGENT        │  On-chain Score ↓
      └───────┬───────┘
              │
              ▼
      ┌───────────────┐
      │   COMPOSITE   │  research_score * 0.45 + onchain_score * 0.55
      │   SCORER      │  Hard floor: onchain < 30 = no alert
      └───────┬───────┘
              │
              ▼
      ┌───────────────┐
      │   TELEGRAM    │  Score >= 75: HIGH CONVICTION | >= 55: WORTH A LOOK
      │   ALERTER     │
      └───────────────┘
```

## Tech Stack
- **Language**: Python 3.11+
- **Storage**: SQLite via aiosqlite (single DB file, no server dependency)
- **APIs**: DexScreener (free, no key), GeckoTerminal (free, no key), Basescan (free tier, key required), Claude API (classification + synthesis), GitHub API (public, optional key), Telegram Bot API
- **Scheduling**: APScheduler or cron via scheduler module
- **HTTP**: httpx (async) with per-domain rate limiting and exponential backoff

## Project Structure

```
base-gem-scanner/
├── CLAUDE.md                  # This file
├── README.md                  # Setup & usage
├── requirements.txt
├── .env.example
├── config/
│   ├── __init__.py
│   ├── settings.py            # All thresholds, weights, API config
│   └── categories.py          # Category keyword maps + classification logic
├── agents/
│   ├── __init__.py
│   ├── screener.py            # Stage 1: discover + filter + categorize
│   ├── researcher.py          # Stage 2: research DD
│   └── onchain.py             # Stage 3: on-chain analysis
├── scoring/
│   ├── __init__.py
│   ├── research_score.py      # Research DD scoring
│   ├── onchain_score.py       # On-chain scoring
│   └── composite.py           # Final composite + alert threshold
├── alerts/
│   ├── __init__.py
│   └── telegram.py            # Telegram bot messaging
├── storage/
│   ├── __init__.py
│   └── db.py                  # SQLite schema, CRUD
├── pipeline.py                # Orchestrator
├── scheduler.py               # Scheduled execution + CLI
└── utils/
    ├── __init__.py
    ├── http_client.py         # Async HTTP with rate limiting, retry
    └── helpers.py             # Shared utilities
```

## Database Schema (SQLite)

### tokens
Primary table. One row per unique token contract discovered.
```sql
CREATE TABLE tokens (
    contract_address TEXT PRIMARY KEY,
    chain TEXT DEFAULT 'base',
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    pair_address TEXT,
    dex TEXT,
    fdv REAL,
    market_cap REAL,
    liquidity_usd REAL,
    volume_24h REAL,
    price_usd REAL,
    pair_created_at INTEGER,          -- unix timestamp
    category TEXT,                     -- 'ai', 'meme', 'privacy', 'defi', 'other'
    category_confidence REAL,          -- 0.0-1.0
    in_accumulation INTEGER DEFAULT 0, -- boolean flag
    first_seen_at TEXT DEFAULT (datetime('now')),
    last_updated_at TEXT DEFAULT (datetime('now')),
    status TEXT DEFAULT 'screened'      -- screened | researching | analyzed | alerted | dismissed
);
```

### research_scores
One row per research DD pass on a token.
```sql
CREATE TABLE research_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_address TEXT NOT NULL REFERENCES tokens(contract_address),
    website_exists INTEGER,
    docs_exists INTEGER,
    docs_quality_score REAL,           -- 0-10
    twitter_exists INTEGER,
    twitter_followers INTEGER,
    twitter_activity_score REAL,       -- 0-10
    telegram_exists INTEGER,
    telegram_members INTEGER,
    github_exists INTEGER,
    github_repos INTEGER,
    github_commits_30d INTEGER,
    github_contributors INTEGER,
    github_score REAL,                 -- 0-10
    catalyst_notes TEXT,               -- JSON array of identified catalysts
    catalyst_score REAL,               -- 0-10
    claude_summary TEXT,               -- Claude API synthesis
    total_research_score REAL,         -- weighted composite 0-100
    scored_at TEXT DEFAULT (datetime('now'))
);
```

### onchain_scores
One row per on-chain DD pass on a token.
```sql
CREATE TABLE onchain_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_address TEXT NOT NULL REFERENCES tokens(contract_address),
    total_holders INTEGER,
    top10_concentration REAL,          -- %
    top20_concentration REAL,
    herfindahl_index REAL,
    deployer_address TEXT,
    deployer_still_holding INTEGER,
    deployer_pct REAL,
    suspected_insider_wallets INTEGER,
    insider_total_pct REAL,
    bundle_flags TEXT,                 -- JSON
    lp_locked INTEGER,
    lp_lock_duration_days INTEGER,
    lp_lock_pct REAL,
    contract_verified INTEGER,
    contract_renounced INTEGER,
    honeypot_risk INTEGER,
    total_onchain_score REAL,          -- weighted composite 0-100
    scored_at TEXT DEFAULT (datetime('now'))
);
```

### alerts
Log of all alerts sent.
```sql
CREATE TABLE alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_address TEXT NOT NULL REFERENCES tokens(contract_address),
    composite_score REAL,
    research_score REAL,
    onchain_score REAL,
    alert_type TEXT,                    -- 'new_gem', 'score_upgrade', 'catalyst_trigger'
    message_text TEXT,
    sent_at TEXT DEFAULT (datetime('now')),
    telegram_message_id TEXT,
    user_verdict TEXT                   -- manually set: 'bought', 'passed', 'rugged', 'mooned'
);
```

## Agent Specifications

### Agent 1: Screener (`agents/screener.py`)

**Input**: None (pulls from external APIs)
**Output**: Categorized tokens inserted into `tokens` table

**Discovery Strategy** (this is the hardest engineering problem — see FOCUS_AND_ENHANCEMENTS.md):
1. **Primary — GeckoTerminal**: `GET https://api.geckoterminal.com/api/v2/networks/base/pools?page={N}&sort=h24_volume_usd_desc` — paginate through pools, extract token addresses. This gives systematic coverage with better pagination than DexScreener.
2. **Secondary — DexScreener enrichment**: `GET https://api.dexscreener.com/tokens/v1/base/{comma_separated_addresses}` — batch up to 30 addresses per call. Better metadata, social links, price change data.
3. **Supplementary — Keyword search**: DexScreener `GET /latest/dex/search?q={term}` with AI-related search terms to catch tokens not surfacing in volume-sorted listings.
4. **Token profiles**: `GET https://api.dexscreener.com/token-profiles/latest/v1` filtered to Base chain for recently boosted/profiled tokens.

**Filters** (apply locally after fetching):
- FDV between $100,000 and $1,000,000
- Pair created within last 180 days
- Minimum liquidity: $10,000
- Minimum 24h volume: $500

**Accumulation Detection** (two-tier — see FOCUS_AND_ENHANCEMENTS.md for limitations):
- **Fast proxy**: DexScreener price change percentages (5m, 1h, 6h, 24h) — low absolute change across all timeframes = candidate
- **Refined**: GeckoTerminal OHLCV `GET /networks/base/pools/{pool}/ohlcv/day` for candidates that pass fast filter
- Criteria: price within ±30% of 30d mean, no >100% single-day spike in 14d, NOT in sustained downtrend (>60% drawdown from 30d high = dead)
- If OHLCV unavailable, degrade to fast proxy only and flag confidence level

**Categorization** (tiered to minimize Claude API spend):
1. **Keyword match** (`config/categories.py`) — handles ~70% of tokens, zero API cost
2. **Website scrape** — for ambiguous tokens, fetch website and scan for category signals
3. **Claude API** — final arbiter for remaining ambiguous tokens. Batch where possible.
- Categories: `ai`, `meme`, `privacy`, `defi`, `gaming`, `social`, `other`
- Keywords like 'agent' and 'model' are ambiguous — require multi-signal confirmation

**Category Keyword Maps** (`config/categories.py`):
```python
AI_KEYWORDS = [
    'ai', 'artificial intelligence', 'machine learning', 'neural', 'gpt',
    'llm', 'agent', 'autonomous', 'inference', 'cognitive', 'deeplearn',
    'transformer', 'diffusion', 'generative', 'copilot', 'sentient',
    'agi', 'compute', 'gpu', 'model', 'training', 'dataset'
]

MEME_KEYWORDS = [
    'pepe', 'doge', 'shib', 'inu', 'moon', 'elon', 'wojak', 'chad',
    'frog', 'cat', 'dog', 'baby', 'cum', 'safe', 'rocket', 'lambo',
    'based', 'gigachad', 'npc', 'mog', 'goat'
]

PRIVACY_KEYWORDS = [
    'privacy', 'private', 'anonymous', 'zero knowledge', 'zk', 'mixer',
    'stealth', 'confidential', 'encrypted', 'hidden', 'secret'
]
```

Only `category = 'ai'` tokens pass to next stage.

### Agent 2: Research DD (`agents/researcher.py`)

**Input**: AI-categorized tokens from `tokens` table where `status = 'screened'`
**Output**: Research scores written to `research_scores` table

**Sub-tasks**:

1. **Website & Docs Check**
   - Resolve website from DexScreener profile or on-chain metadata
   - HTTP HEAD for existence + content scrape
   - Look for /docs, /whitepaper, /gitbook links
   - Score: exists (2pts), technical content (3pts), roadmap (2pts), tokenomics section (2pts), professional presentation (1pt) → 0-10

2. **Social Media Activity**
   - **Twitter/X**: Find handle from website links. MVP scoring: account exists (2pts), follower tiers (0-6pts: >500=2, >2000=4, >10000=6), account age >30d (2pts) → 0-10. Full engagement metrics deferred (X API pricing).
   - **Telegram**: Find group via website. Member count, activity level.
   - **Discord**: Note existence only.

3. **GitHub Analysis**
   - Search: `GET https://api.github.com/search/repositories?q={token_name}+{token_symbol}`
   - Score: repo exists (2pts), >10 commits/30d (3pts), >1 contributor (2pts), last commit <7d ago (3pts) → 0-10
   - No GitHub = 0 (notable but not auto-disqualifying for closed-source AI projects)

4. **Catalyst Identification**
   - Scan docs/blog/twitter for upcoming launches, partnerships, listings, token events
   - Claude API to extract and summarize catalysts from scraped content
   - Score: catalyst within 30d (5pts), within 90d (3pts), vague timeline (1pt), none (0pts) → 0-10

5. **Claude API Synthesis**
   - Send all gathered data to Claude
   - Prompt: "Assess: legitimacy (1-10), team competence signals (1-10), product-market fit (1-10), red flags. Be skeptical."
   - Store in `claude_summary`

**Composite Research Score** (0-100):
```
total = (docs_quality * 2.0) + (twitter_activity * 2.5) + (github_score * 3.0) + (catalyst_score * 2.5)
```
Weights: code > catalysts ≈ social > docs. All configurable in `config/settings.py`.

### Agent 3: On-chain DD (`agents/onchain.py`)

**Input**: AI tokens with `research_score >= RESEARCH_THRESHOLD` (default 40)
**Output**: On-chain scores written to `onchain_scores` table

**Data Sources**:
- Basescan API: `https://api.basescan.org/api`
- Base RPC (public or Alchemy/Infura) for eth_call
- Contract source from Basescan

**Sub-tasks**:

1. **Holder Distribution**
   - Basescan `?module=token&action=tokenholderlist&contractaddress={addr}`
   - Calculate top-10/top-20 concentration, HHI
   - Exclude: null address, DEX routers, LP pairs, bridge contracts (maintain list in config)
   - Score: top-10 <30% (10pts), <50% (7pts), <70% (4pts), >70% (0pts)

2. **Insider/Bundle Detection**
   - Fetch Transfer events first ~100 blocks after deployment via `?module=logs&action=getLogs`
   - Extract early buyer addresses
   - 1-hop funding source trace: for each buyer, check where their ETH came from
   - Flag: N>3 wallets funded by same EOA within 48hrs of launch = bundle
   - Flag: multiple buys in same block = sniper/bundle
   - Flag: deployer-connected wallets still holding (excluding LP)
   - Score: 0 flags (10pts), 1-2 minor (7pts), 3-5 (4pts), >5 or major bundle (0pts)

3. **LP Lock Check**
   - Query known locker contracts on Base (Team.Finance, UNCX, Unicrypt)
   - Check if LP tokens sent to burn address (0x000...dead)
   - Score: >90% locked >6mo (10pts), >80% locked >3mo (7pts), partial (4pts), none (0pts)

4. **Contract Safety**
   - Verified on Basescan: `?module=contract&action=getabi`
   - Ownership renounced: check ABI for owner functions
   - Honeypot simulation: eth_call buy+sell if RPC supports state override, else check source for transfer restrictions
   - Score: verified + renounced + no honeypot (10pts), verified + not renounced (5pts), not verified (0pts)

**Composite On-chain Score** (0-100):
```
total = (holder_distribution * 2.5) + (insider_detection * 3.0) + (lp_lock * 2.5) + (contract_safety * 2.0)
```
Weights: insiders > distribution ≈ LP > contract. All configurable.

### Composite Scorer (`scoring/composite.py`)

```
final_score = (research_score * 0.45) + (onchain_score * 0.55)
```

On-chain weighted higher — on-chain red flags are harder to fake than a nice website.

**Alert Thresholds**:
- `>= 75` → 🟢 HIGH CONVICTION GEM
- `>= 55` → 🟡 WORTH A LOOK
- `< 55` → Logged, no alert
- `onchain_score < 30` → NO alert regardless (hard gate)

### Telegram Alerter (`alerts/telegram.py`)

**Message Format**:
```
🔍 BASE GEM ALERT — {symbol} ({name})

📊 Scores
  Research:  {research_score}/100
  On-chain:  {onchain_score}/100
  Composite: {composite_score}/100

💰 Market Data
  FDV: ${fdv}
  Liquidity: ${liquidity}
  24h Vol: ${volume}
  Age: {days} days

🔗 Links
  DexScreener: {url}
  Contract: {basescan_url}
  Website: {website}
  Twitter: {twitter}
  GitHub: {github}

📋 Summary
{claude_summary}

⚠️ Flags: {flags_summary}
```

## Config Reference (`config/settings.py`)

```python
# --- Screening Filters ---
FDV_MIN = 100_000
FDV_MAX = 1_000_000
MAX_TOKEN_AGE_DAYS = 180
MIN_LIQUIDITY_USD = 10_000
MIN_VOLUME_24H = 500

# --- Accumulation Detection ---
ACCUMULATION_PRICE_BAND = 0.30
ACCUMULATION_MAX_SPIKE = 1.00
ACCUMULATION_MAX_DRAWDOWN = 0.60

# --- Research Scoring Weights ---
WEIGHT_DOCS = 2.0
WEIGHT_SOCIAL = 2.5
WEIGHT_GITHUB = 3.0
WEIGHT_CATALYST = 2.5

# --- On-chain Scoring Weights ---
WEIGHT_HOLDER_DIST = 2.5
WEIGHT_INSIDER = 3.0
WEIGHT_LP_LOCK = 2.5
WEIGHT_CONTRACT = 2.0

# --- Composite ---
WEIGHT_RESEARCH = 0.45
WEIGHT_ONCHAIN = 0.55

# --- Thresholds ---
RESEARCH_THRESHOLD = 40          # Minimum research score to proceed to on-chain
ALERT_THRESHOLD_HIGH = 75
ALERT_THRESHOLD_MEDIUM = 55
ONCHAIN_HARD_FLOOR = 30

# --- Rate Limiting (requests per second) ---
DEXSCREENER_RATE_LIMIT = 5
GECKOTERMINAL_RATE_LIMIT = 5
BASESCAN_RATE_LIMIT = 5
CLAUDE_API_RATE_LIMIT = 2
GITHUB_RATE_LIMIT = 10

# --- Scheduling ---
SCAN_INTERVAL_HOURS = 6

# --- Known System Addresses (exclude from holder analysis) ---
EXCLUDED_ADDRESSES = [
    "0x0000000000000000000000000000000000000000",  # null
    "0x000000000000000000000000000000000000dEaD",  # burn
    # Add Base DEX routers, LP factory addresses as discovered
]
```

## Environment Variables (`.env`)

```
BASESCAN_API_KEY=
ANTHROPIC_API_KEY=
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
GITHUB_TOKEN=
BASE_RPC_URL=https://mainnet.base.org
```

## Key Implementation Notes

1. **Token discovery** is the hardest problem. GeckoTerminal for systematic discovery, DexScreener for enrichment, keyword searches for supplementary coverage. Test both APIs early — free tiers may have undocumented quirks.

2. **Rate limiting** in the HTTP client layer, not in agents. Per-domain `asyncio.Semaphore`. If blocked, the pipeline is dead.

3. **Idempotency.** `INSERT OR IGNORE` / `ON CONFLICT` for tokens. Don't re-score tokens scored in last 24h unless forced.

4. **Basescan free tier** = 5 calls/sec. On-chain agent is the bottleneck. Priority queue: research DD first, on-chain only for tokens above research threshold.

5. **Claude API** is the expensive part. Keyword classification first (free), Claude only for ambiguous tokens. Cache all Claude responses.

6. **Bundle detection is heuristic.** Flag but don't auto-dismiss. Human makes the final call.

7. **Manual injection endpoint**: allow feeding contract addresses directly into the pipeline, bypassing discovery. Build early — discovery will miss tokens.

8. **`--dry-run` flag**: full pipeline, alerts to console not Telegram.

## Known Fragilities (Design for Future Replacement)

These components are MVP compromises. Write them as isolated, swappable functions — not woven into surrounding logic — so they can be upgraded without refactoring.

1. **Accumulation detection** (`screener.py`): The fast proxy (DexScreener price change percentages) will have a meaningful false positive rate. Isolate the accumulation check into its own function with a clear signature: `async def detect_accumulation(token_data: TokenData) -> tuple[bool, float]` returning (is_accumulating, confidence). This function WILL be replaced with a proper OHLCV-based model later. Don't inline the logic.

2. **Twitter scoring** (`researcher.py`): MVP uses follower count tiers only — no engagement metrics. Isolate into `def score_twitter(profile_data: dict) -> float`. Will be upgraded when we add scraping or a paid API.

3. **LP locker detection** (`onchain.py`): We only check known locker contracts. The list will grow. Store locker addresses in `config/settings.py` as `KNOWN_LP_LOCKERS: list[str]`, not hardcoded in the agent. Add a fallback: if LP tokens are held by a contract (not an EOA) that isn't in our list, flag as "unknown locker — manual review" rather than scoring as unlocked.

4. **Token discovery coverage**: GeckoTerminal volume-sorted pagination biases against the quiet tokens we actually want. Build the manual injection path (`pipeline.py` should accept an optional `inject_addresses: list[str]` parameter) in Phase 1, not as an afterthought. This is not a nice-to-have — it's how the tool stays useful when discovery misses something.

5. **Category classification**: The keyword → website → Claude tiered approach means some tokens get classified by different methods with different confidence levels. Always store `category_confidence` (1.0 for Claude classification, 0.7 for keyword match, 0.5 for website scrape). Downstream agents can use this to weight their effort.
