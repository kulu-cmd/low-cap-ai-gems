# Architecture Decisions & Risk Notes

## ADR-1: Token Discovery Strategy

**Problem**: No single API gives us "all Base tokens between 100k-1M FDV."

**Decision**: GeckoTerminal as primary discovery → DexScreener for enrichment.

**Rationale**: GeckoTerminal's `/networks/base/pools` endpoint supports pagination and sorting by volume, giving us a systematic crawl. DexScreener's search endpoint is better for enrichment (more metadata, social links) but worse for discovery (no FDV filter, poor pagination). Using both gives us coverage + data quality.

**Risk**: We may miss tokens that have very low volume and don't appear in paginated pool listings. Mitigation: supplement with periodic keyword-based searches ("ai base chain", etc.) on DexScreener search endpoint.

---

## ADR-2: Accumulation Detection with Limited Data

**Problem**: Free APIs don't give us clean 30-day OHLCV for every micro-cap Base token.

**Decision**: Two-tier approach:
1. **Fast filter** using DexScreener price change percentages (5m, 1h, 6h, 24h) — tokens with low absolute change across all timeframes are accumulation candidates
2. **Refined check** using GeckoTerminal OHLCV endpoint (`/networks/base/pools/{pool}/ohlcv/day`) for tokens that pass the fast filter

**Risk**: Fast filter has false positives (dead tokens look like accumulation). The >60% drawdown filter and minimum volume floor mitigate this but won't catch everything. Human review via Telegram alerts is the final filter.

---

## ADR-3: Insider Detection is Heuristic

**Problem**: True bundle detection requires tracing funding sources across multiple hops, which is RPC-intensive and time-consuming.

**Decision**: Limit to 1-hop funding source tracing for early buyers (first 100 blocks). Flag but don't auto-dismiss.

**Rationale**: Sophisticated insiders use multiple hops and fresh wallets. We'll catch unsophisticated bundling (same funder → multiple wallets → buy in same block) which is the majority of micro-cap manipulation. The score penalizes flags but the alert still fires — KB makes the final call.

**Future**: Could integrate with Arkham or Bubblemaps API if we want deeper tracing. These are paid services. Worth evaluating after MVP proves the pipeline works.

---

## ADR-4: Claude API Usage Budget

**Problem**: Claude API calls are the most expensive part of the pipeline per-run.

**Decision**: Minimize calls through tiered classification:
1. Keyword match handles ~70% of tokens (zero API cost)
2. Claude classification only for ambiguous tokens (~10-20% of total)
3. Claude synthesis runs only on tokens that pass research threshold (~5-10 tokens per run)
4. Cache all Claude responses — never re-classify a token that already has high-confidence category

**Estimated cost per run**: ~$0.50-2.00 depending on how many ambiguous tokens are discovered. At 4 runs/day = ~$2-8/day.

---

## ADR-5: Why Not a Real-time System

**Decision**: Batch pipeline on 6-hour schedule, not websocket/streaming.

**Rationale**: We're looking for tokens in **accumulation** — by definition these are slow-moving. A 6-hour scan frequency is more than sufficient. Real-time adds complexity (websocket management, state handling, crash recovery) for zero incremental alpha on accumulation plays. If we later want to add "new token launch" alerts, that's a separate pipeline with different architecture.

---

## Known Limitations (MVP)

1. **Twitter engagement metrics** are hard to get without paid API. MVP scores on follower count + account existence. Upgrade path: use a Twitter scraping service or Nitter instance.

2. **LP locker detection** depends on knowing which locker contracts are deployed on Base. Need to research and maintain a list. If LP is locked via an unknown contract, we'll miss it.

3. **Honeypot simulation** requires an RPC endpoint that supports eth_call with state override. Public Base RPC may not support this. Fallback: check for common honeypot patterns in contract source code (if verified).

4. **False positive rate on categorization** will be non-zero. Some tokens use AI buzzwords for marketing but aren't real AI projects. The research DD agent is designed to catch this (no GitHub, no docs = low score even if name says "AI").

5. **Basescan free tier** limits may require us to spread on-chain analysis across multiple pipeline runs rather than analyzing all tokens in a single batch. Implement a queue/priority system if this becomes a bottleneck.
