# Critical Focus Areas, Weak Points & Future Enhancements

## PART 1: Where to Focus During Build & Early Operation

### 1. Token Discovery Coverage (HIGHEST PRIORITY)

**Why it matters**: Everything downstream depends on the screener finding tokens. A perfect scoring pipeline is worthless if it never sees the gems.

**The gap**: Free APIs are designed for looking up known tokens, not discovering unknown ones. GeckoTerminal's pool listing is volume-sorted, which creates a bias — the quietest accumulation-phase tokens (exactly what we want) are the ones least likely to appear in volume-sorted results. We're using a volume-biased discovery method to find low-volume tokens. That's a structural tension.

**What to watch during early runs**:
- How many pages deep does GeckoTerminal go before we stop seeing tokens in our FDV range?
- Are we finding tokens we already know about from manual research? If not, the discovery net has holes.
- What percentage of tokens discovered are already >6 months old or outside FDV range? High noise ratio means we're wasting API budget on filtering.

**Mitigation during build**: Add a manual injection endpoint — a way to feed specific contract addresses directly into the pipeline, bypassing discovery. This lets you use the DD pipeline even when discovery misses something. Low effort, high optionality.

---

### 2. Accumulation Detection Accuracy (HIGH PRIORITY)

**Why it matters**: This is the core thesis — we're screening for tokens in accumulation, not just "small tokens on Base." Without a reliable accumulation signal, this is just a low-cap screener with extra steps.

**The gap**: Proper accumulation detection requires multi-week price history at daily or 4h granularity. Free APIs give us snapshots (current price, 24h change, maybe 7d change). We're approximating a time-series signal from point-in-time data. The proxy heuristic (low absolute change across multiple timeframes) will produce false positives:
- Dead tokens with no activity look like accumulation
- Tokens in a slow bleed can have low short-term volatility
- A token that pumped 3 days ago and is now consolidating passes the 24h-change filter

**What to watch**: After the first few runs, manually review every token flagged as "in accumulation" and check its chart on DexScreener. Track the false positive rate. If it's >50%, the heuristic needs tuning.

**Mitigation during build**: Store the raw price data points we do have (price_usd, 24h change, etc.) in the tokens table on every run. After a few days of runs, we'll have our own time series from successive snapshots. A future enhancement can use this accumulated history for better accumulation detection.

---

### 3. Category Classification Precision (MEDIUM-HIGH PRIORITY)

**Why it matters**: We're filtering to AI tokens only. A false negative (real AI token classified as "other") means we miss a gem. A false positive (meme coin with "AI" in the name classified as AI) wastes DD pipeline budget on junk.

**The gap**: The keyword approach is brittle in both directions:
- "Agent" matches AI and also matches insurance/real estate tokens
- "Neural" matches AI and also meme coins that just use the word
- Genuinely novel AI tokens may not use any keywords in our list
- Some real AI projects rebrand or use creative names that don't signal their category

**What to watch**: Track classification accuracy by comparing keyword-only classification vs Claude API classification for the same tokens. If they diverge >20% of the time, the keyword map needs work.

**Mitigation during build**: Always run Claude API classification as a validation pass on keyword-classified tokens, at least in early runs. Once we trust the keyword maps, we can use Claude only for ambiguous cases. Store both the keyword classification and Claude classification separately so we can measure divergence.

---

### 4. On-chain Agent Basescan Rate Limits (MEDIUM PRIORITY)

**Why it matters**: The on-chain agent makes the most API calls per token — holder list, transfer events, contract ABI, potentially multiple eth_call simulations. With Basescan free tier at 5 calls/sec, a single token's full on-chain analysis might take 10-15 API calls. Ten tokens = 100-150 calls = 20-30 seconds minimum just waiting on rate limits.

**The gap**: If the screener surfaces 20+ AI tokens per run (plausible on a chain as active as Base), the on-chain agent becomes the bottleneck. The pipeline could take 10+ minutes just for on-chain DD.

**What to watch**: Time the on-chain agent per token. If it's >30 seconds per token, we need to optimize.

**Mitigation during build**: 
- Implement a priority queue: score research DD first, then only run on-chain on tokens above the research threshold. This filters out low-quality tokens before the expensive stage.
- Cache Basescan responses aggressively — holder distributions don't change by the minute.
- Consider a Basescan Pro key ($199/year) if the free tier becomes a real constraint. Worth it if the pipeline is producing actionable alerts.

---

### 5. Scoring Calibration (MEDIUM PRIORITY)

**Why it matters**: The scoring weights in CLAUDE.md are reasonable guesses, not empirically calibrated. We don't know yet whether a 75-score token is actually more likely to be a gem than a 55-score token.

**The gap**: There's no ground truth. We can't backtest this scoring model because we're inventing it. The weights (research 45%, on-chain 55%, insider detection 3.0x, GitHub 3.0x, etc.) reflect my priors about what matters, but they haven't been validated against real outcomes.

**What to watch**: After 2-4 weeks of operation, review every token that scored >55. Did you actually take a position? Did it perform? Did any tokens you dismissed later turn out to be winners? This feedback loop is the only way to calibrate.

**Mitigation during build**: Make every weight configurable in settings.py (already specified). Log the full score breakdown in every alert so you can reconstruct the reasoning. Add a `user_verdict` field to the alerts table (manually populated) — "bought", "passed", "rugged", "mooned" — for future calibration.

---

## PART 2: Weakest Components in the Current Design

### Weakness 1: Twitter/Social Scoring is Thin

The MVP scores Twitter based on follower count tiers and account existence. This misses the most important signals: engagement rate, follower quality (bots vs real), growth trajectory, and content quality. A token with 500 real engaged followers is far more promising than one with 10,000 bought followers.

**Impact**: Research DD scores will have a noisy social component, reducing composite score reliability. Social presence is one of the strongest signals for micro-cap legitimacy.

**Why it's weak now**: X/Twitter API pricing makes real engagement analysis prohibitively expensive for an MVP. Free alternatives (scraping, Nitter) are unreliable and break frequently.

### Weakness 2: No Cross-referencing of Related Tokens

The pipeline treats every token independently. It doesn't detect that three "AI" tokens were all deployed by the same address, or that two tokens share the same website template, or that a cluster of tokens appeared on the same day with similar contract code. In the micro-cap space, serial deployers launching multiple tokens is a common pattern — sometimes it's a developer iterating, sometimes it's a scammer recycling.

**Impact**: We might alert on five tokens that are actually the same team's serial deployments, wasting attention. Or miss the signal that a deployer's previous token rugged.

### Weakness 3: Accumulation Detection is the Weakest Signal

As discussed above, our accumulation proxy is the least reliable component in the pipeline. It will have both meaningful false positive and false negative rates. In the worst case it degenerates to "price hasn't moved much recently" which is a necessary but not sufficient condition for accumulation.

**Impact**: The pipeline's core thesis (find tokens in accumulation) rests on the weakest signal. This doesn't invalidate the tool — even without perfect accumulation detection, the DD pipeline is valuable — but it means the "accumulation" label should be treated as suggestive rather than definitive.

### Weakness 4: LP Lock Detection Coverage

The spec checks specific known locker contracts. But on Base, LP might be locked through contracts we don't have in our list, sent to a burn address we don't recognize, or managed through a novel mechanism. LP lock is binary in our scoring (locked = good, unlocked = bad) but the reality is more nuanced — partial locks, short lock durations, and lockable-but-not-locked LP all carry different risk profiles.

**Impact**: Tokens with locked LP through unknown mechanisms get penalized unfairly. Tokens with technically-locked-but-actually-unlockable LP get a free pass.

### Weakness 5: Static Scoring in a Dynamic Environment

The pipeline scores a token once and alerts. But micro-caps change fast — a token might get a mediocre score today and then ship a major update, get a listing, or see insider wallets dump. The current design doesn't re-score or track changes over time in a structured way.

**Impact**: We might miss tokens that improve after initial screening, or hold conviction on tokens where the fundamentals have deteriorated.

---

## PART 3: Future Enhancements (Ordered by Impact/Effort)

### Tier 1 — High Impact, Reasonable Effort

**1. Historical Score Tracking & Change Alerts**
Store score snapshots over time. Alert not just on "new gem found" but on "score improved by >15 points since last scan" or "on-chain score dropped >20 points (insiders selling?)". This transforms the tool from a one-shot screener into a monitoring system.

**2. Manual Injection + Watchlist Mode**
Allow feeding specific contract addresses into the pipeline directly, bypassing discovery. Useful for: tokens found through Twitter/CT, tokens recommended by others, tokens you want to monitor that are outside the FDV range. This also enables a "watchlist" — tokens you're tracking but haven't bought yet — that get re-scored every run.

**3. Deployer Cross-reference Database**
Build a table of deployer addresses and their tokens. Before scoring any new token, check if the deployer has launched other tokens. If yes, what happened to them? If a deployer's previous tokens all rugged, that's a strong negative signal. If they shipped and grew, it's a positive signal. This is cheap to build (just a SQL join) and adds a powerful contextual layer.

**4. Improved Accumulation Detection via Self-Built Price History**
After a few weeks of pipeline runs, we'll have periodic price snapshots for every token in our universe. Build a proper accumulation detection model using this self-collected time series: Bollinger Band width compression, volume profile, and ADX (average directional index) adapted for the data frequency we have. This directly addresses the weakest component.

### Tier 2 — High Impact, Higher Effort

**5. Twitter Engagement Analysis via Scraping or Proxy**
Investigate using a headless browser or third-party scraping service to get real engagement metrics. Even basic metrics (likes/replies per tweet over last 10 tweets, follower growth rate) would dramatically improve the social scoring component. Nitter instances, if available, or services like SocialBlade/TweetScout.

**6. Contract Code Similarity Analysis**
When contract source is verified on Basescan, hash the bytecode or AST and compare against known contract templates. Many rug-pull tokens use identical or near-identical code. A "this contract is 98% similar to 15 other tokens, 12 of which rugged" signal would be extremely valuable. This could also identify legitimate forks of known good contracts.

**7. Cluster Analysis on Wallet Networks**
Expand the 1-hop insider detection to a proper graph analysis. Build a wallet interaction graph for each token's early buyers, then run community detection algorithms to identify clusters. This catches more sophisticated bundling (2-3 hop indirection) without requiring prohibitively many RPC calls — fetch the data once, analyze in-memory.

**8. Multi-chain Expansion**
The architecture is chain-agnostic in principle. The agents use chain-specific API endpoints but the pipeline logic, scoring, and alerting are chain-independent. Extending to Solana, Arbitrum, or other chains means: new API adapters (Solscan for Solana, Arbiscan for Arbitrum), updated LP locker contract lists, and chain-specific insider detection heuristics. Solana in particular has a very active micro-cap AI token scene.

### Tier 3 — Speculative / Research Phase

**9. Sentiment Analysis from CT (Crypto Twitter)**
Monitor crypto Twitter for mentions of tokens in our universe. A sudden spike in mentions from high-quality accounts (not bots) before a price move is a strong signal. This requires building or buying a Twitter monitoring pipeline, which is a project in itself, but the signal is powerful.

**10. On-chain Activity Scoring**
Beyond holder distribution, score the token's on-chain activity: unique daily active addresses, transaction count trends, DEX volume trends, new holder growth rate. These are leading indicators of organic adoption vs manufactured activity.

**11. Auto-calibration via Outcome Tracking**
Once we have enough alerts with user verdicts (bought/passed/rugged/mooned), build a feedback loop that adjusts scoring weights based on which factors best predicted outcomes. This is essentially a lightweight ML model trained on our own data. Needs ~50-100 labeled outcomes to be useful.

**12. Integration with Trading Execution**
If the pipeline proves consistently valuable, integrate with Hyperliquid or a Base DEX for semi-automated position entry. The pipeline identifies the token, you approve via Telegram inline button, and a bot executes the buy with predefined size/slippage parameters. High conviction required before building this — the scoring model needs to be validated first.

---

## Summary: What to Expect from MVP

The MVP will be a functional pipeline that finds and scores AI tokens on Base. It will have real value as a screening and DD acceleration tool even with its limitations. The key mental model: **treat the pipeline's output as a curated research queue, not as trade signals.** Every alert should lead to 5-10 minutes of your own chart + contract review before any position.

The biggest risk is not that the scoring is wrong — it's that the discovery net misses good tokens entirely. The manual injection enhancement (Tier 1, item 2) should be built early to hedge this.

After 2-3 weeks of operation, you'll have enough data to know which scoring components are predictive and which are noise. That's when the real optimization begins.
