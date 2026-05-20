"""
Stage 1: Discover Base chain tokens, filter, detect accumulation, categorize.
Only ai-categorized tokens pass to Stage 2.
"""

import asyncio
import logging
import time
from datetime import datetime, timezone

import anthropic

from config.categories import keyword_classify
from config.settings import (
    AI_SEARCH_TERMS,
    ANTHROPIC_API_KEY,
    CLAUDE_MODEL,
    DEXSCREENER_BASE,
    DEXSCREENER_BATCH_SIZE,
    FDV_MAX,
    FDV_MIN,
    GECKOTERMINAL_BASE,
    GECKOTERMINAL_DISCOVERY_PAGES,
    MAX_TOKEN_AGE_DAYS,
    MIN_LIQUIDITY_USD,
    MIN_VOLUME_24H,
)
from storage.db import upsert_token
from utils import http_client
from utils.helpers import extract_twitter_handle
from utils.models import TokenData

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

async def _discover_geckoterminal_addresses(pages: int = GECKOTERMINAL_DISCOVERY_PAGES) -> list[str]:
    """Paginate GeckoTerminal pool listings, extract base token addresses."""
    addresses: set[str] = set()
    for page in range(1, pages + 1):
        data = await http_client.get_json(
            f"{GECKOTERMINAL_BASE}/networks/base/pools",
            params={"page": page, "sort": "h24_volume_usd_desc"},
        )
        if not data:
            break
        pools = data.get("data", [])
        if not pools:
            break
        for pool in pools:
            base_token_ref = (
                pool.get("relationships", {})
                .get("base_token", {})
                .get("data", {})
                .get("id", "")
            )
            # ID format: "base_0x{address}"
            if "_" in base_token_ref:
                addr = base_token_ref.split("_", 1)[1]
                if addr.startswith("0x"):
                    addresses.add(addr.lower())
        logger.debug("GeckoTerminal page %d: %d pools scanned", page, len(pools))
    logger.info("GeckoTerminal discovery: %d unique addresses", len(addresses))
    return list(addresses)


def _parse_dexscreener_pair(pair: dict) -> TokenData | None:
    """Parse a DexScreener pair dict into a TokenData. Returns None if base token missing."""
    base = pair.get("baseToken", {})
    address = base.get("address", "").lower()
    if not address or not address.startswith("0x"):
        return None

    info = pair.get("info", {})
    websites = info.get("websites", [])
    website_url = websites[0].get("url") if websites else None

    twitter_handle: str | None = None
    telegram_url: str | None = None
    for social in info.get("socials", []):
        stype = social.get("type", "").lower()
        surl = social.get("url", "")
        if stype == "twitter":
            twitter_handle = extract_twitter_handle(surl)
        elif stype == "telegram":
            telegram_url = surl

    price_change = pair.get("priceChange", {})
    liquidity = pair.get("liquidity", {})
    volume = pair.get("volume", {})

    pair_created_at = pair.get("pairCreatedAt")  # milliseconds epoch

    return TokenData(
        contract_address=address,
        symbol=base.get("symbol", "UNKNOWN"),
        name=base.get("name", "Unknown"),
        chain="base",
        pair_address=pair.get("pairAddress", "").lower() or None,
        dex=pair.get("dexId"),
        fdv=pair.get("fdv"),
        market_cap=pair.get("marketCap"),
        liquidity_usd=liquidity.get("usd"),
        volume_24h=volume.get("h24"),
        price_usd=float(pair.get("priceUsd") or 0) or None,
        pair_created_at=pair_created_at,
        price_change_5m=price_change.get("m5"),
        price_change_1h=price_change.get("h1"),
        price_change_6h=price_change.get("h6"),
        price_change_24h=price_change.get("h24"),
        website_url=website_url,
        twitter_handle=twitter_handle,
        telegram_url=telegram_url,
    )


async def _enrich_from_dexscreener(addresses: list[str]) -> list[TokenData]:
    """Batch enrich addresses via DexScreener tokens endpoint (max 30 per call)."""
    tokens: list[TokenData] = []
    for i in range(0, len(addresses), DEXSCREENER_BATCH_SIZE):
        batch = addresses[i : i + DEXSCREENER_BATCH_SIZE]
        joined = ",".join(batch)
        data = await http_client.get_json(
            f"{DEXSCREENER_BASE}/tokens/v1/base/{joined}",
        )
        if not data:
            continue
        pairs = data if isinstance(data, list) else data.get("pairs", [])
        for pair in pairs:
            token = _parse_dexscreener_pair(pair)
            if token:
                tokens.append(token)
    logger.info("DexScreener enrichment: %d tokens parsed from %d addresses", len(tokens), len(addresses))
    return tokens


async def _search_dexscreener_keywords() -> list[TokenData]:
    """Supplementary discovery via DexScreener keyword search."""
    seen: set[str] = set()
    tokens: list[TokenData] = []
    for term in AI_SEARCH_TERMS:
        data = await http_client.get_json(
            f"{DEXSCREENER_BASE}/latest/dex/search",
            params={"q": term},
        )
        if not data:
            continue
        for pair in data.get("pairs", []):
            if pair.get("chainId") != "base":
                continue
            token = _parse_dexscreener_pair(pair)
            if token and token.contract_address not in seen:
                seen.add(token.contract_address)
                tokens.append(token)
    logger.info("DexScreener keyword search: %d tokens found", len(tokens))
    return tokens


async def _fetch_token_profiles() -> list[TokenData]:
    """Fetch recently profiled/boosted Base tokens from DexScreener profiles endpoint."""
    data = await http_client.get_json(f"{DEXSCREENER_BASE}/token-profiles/latest/v1")
    if not data:
        return []
    profiles = data if isinstance(data, list) else []
    base_profiles = [p for p in profiles if p.get("chainId") == "base"]
    addresses = [p["tokenAddress"].lower() for p in base_profiles if p.get("tokenAddress")]
    if not addresses:
        return []
    return await _enrich_from_dexscreener(addresses)


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------

def _passes_filters(token: TokenData) -> bool:
    if token.fdv is None or not (FDV_MIN <= token.fdv <= FDV_MAX):
        return False
    if token.liquidity_usd is None or token.liquidity_usd < MIN_LIQUIDITY_USD:
        return False
    if token.volume_24h is None or token.volume_24h < MIN_VOLUME_24H:
        return False
    if token.pair_created_at is not None:
        created_ts = token.pair_created_at / 1000 if token.pair_created_at > 1e10 else token.pair_created_at
        age_days = (time.time() - created_ts) / 86400
        if age_days > MAX_TOKEN_AGE_DAYS:
            return False
    return True


# ---------------------------------------------------------------------------
# Accumulation Detection
# TODO(opus): Replace with OHLCV-based implementation.
# See skills/senior-helper/sessions/accumulation-detection.md once delegated.
# Isolated as a swappable function per CLAUDE.md Known Fragilities #1.
# ---------------------------------------------------------------------------

async def detect_accumulation(token_data: TokenData) -> tuple[bool, float]:
    """
    Detect whether a token is in sideways accumulation.
    Returns (is_accumulating, confidence_0_to_1).

    MVP proxy: uses DexScreener price change percentages.
    Distinguishes dead tokens (no volume) from active pumps (>20% single-timeframe change).
    """
    # Dead token guard — no volume means no accumulation
    if not token_data.volume_24h or token_data.volume_24h < MIN_VOLUME_24H * 2:
        return False, 0.0

    changes = [
        token_data.price_change_5m,
        token_data.price_change_1h,
        token_data.price_change_6h,
        token_data.price_change_24h,
    ]
    available = [c for c in changes if c is not None]
    if not available:
        return False, 0.0

    # Active pump: any single timeframe > 20% absolute change
    max_abs = max(abs(c) for c in available)
    if max_abs > 20.0:
        return False, 0.0

    # Sustained downtrend: 24h down >40%
    if token_data.price_change_24h is not None and token_data.price_change_24h < -40.0:
        return False, 0.0

    # All timeframes within ±15% — sideways consolidation signal
    all_low_volatility = all(abs(c) <= 15.0 for c in available)
    if all_low_volatility:
        # Higher confidence with more data points
        confidence = 0.4 + (len(available) / len(changes)) * 0.3
        return True, round(confidence, 2)

    # Partial signal: most timeframes calm
    calm_count = sum(1 for c in available if abs(c) <= 10.0)
    if calm_count >= 2 and len(available) >= 2:
        return True, 0.3

    return False, 0.0


# ---------------------------------------------------------------------------
# Categorization
# ---------------------------------------------------------------------------

_CLAUDE_CATEGORY_PROMPT = """Categorize this crypto token into exactly one category: ai, meme, privacy, defi, gaming, social, other.

Token Name: {name}
Symbol: {symbol}
Website text excerpt: {website_text}
Description: {description}

Critical rule: AI buzzwords in a token name (neural, agent, gpt, model) do NOT make it an AI project.
A real AI project must show technical substance — actual ML/AI product, not just naming.
Meme coins often use AI words for marketing. If there's no technical substance, classify as meme or other.

Respond with valid JSON only, no markdown:
{{"category": "<one of: ai|meme|privacy|defi|gaming|social|other>", "confidence": <0.0-1.0>, "reasoning": "<one sentence>"}}"""
# TODO(opus): Replace prompt with delegation output from session category-classification-prompt


async def _classify_with_claude(tokens: list[TokenData]) -> dict[str, tuple[str, float]]:
    """
    Classify ambiguous tokens via Claude API.
    Returns {contract_address: (category, confidence)}.
    """
    if not tokens or not ANTHROPIC_API_KEY:
        logger.warning("Claude classification skipped: no tokens or missing API key")
        return {}

    client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
    results: dict[str, tuple[str, float]] = {}

    for token in tokens:
        website_text = ""
        if token.website_url:
            text = await http_client.get_text(token.website_url)
            if text:
                import re
                clean = re.sub(r"<[^>]+>", " ", text)
                website_text = " ".join(clean.split())[:800]

        prompt = _CLAUDE_CATEGORY_PROMPT.format(
            name=token.name,
            symbol=token.symbol,
            website_text=website_text or "(not available)",
            description="(not available)",
        )

        try:
            import json as _json
            message = await client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=256,
                messages=[{"role": "user", "content": prompt}],
            )
            content = message.content[0].text.strip()
            parsed = _json.loads(content)
            category = parsed.get("category", "other")
            confidence = float(parsed.get("confidence", 0.5))
            results[token.contract_address] = (category, confidence)
            logger.debug(
                "Claude classified %s (%s) as %s (%.2f) — %s",
                token.contract_address,
                token.symbol,
                category,
                confidence,
                parsed.get("reasoning", ""),
            )
        except Exception as exc:
            logger.warning(
                "Claude classification failed for %s: %s",
                token.contract_address, exc,
            )
            results[token.contract_address] = ("other", 0.3)

    return results


async def categorize_tokens(tokens: list[TokenData]) -> list[TokenData]:
    """
    Tiered categorization:
    1. Keyword match (~70% handled, zero API cost)
    2. Claude API for remaining ambiguous tokens
    Store category_confidence per known fragility note.
    """
    keyword_classified: list[TokenData] = []
    needs_claude: list[TokenData] = []

    for token in tokens:
        category, confidence = keyword_classify(
            token.name, token.symbol
        )
        if category != "unknown":
            token.category = category
            token.category_confidence = confidence
            keyword_classified.append(token)
        else:
            needs_claude.append(token)

    logger.info(
        "Categorization: %d keyword-classified, %d to Claude",
        len(keyword_classified),
        len(needs_claude),
    )

    if needs_claude:
        claude_results = await _classify_with_claude(needs_claude)
        for token in needs_claude:
            category, confidence = claude_results.get(
                token.contract_address, ("other", 0.3)
            )
            token.category = category
            token.category_confidence = confidence

    return keyword_classified + needs_claude


# ---------------------------------------------------------------------------
# Main screener entry point
# ---------------------------------------------------------------------------

async def run_screener(
    inject_addresses: list[str] | None = None,
) -> list[TokenData]:
    """
    Full screener pipeline. Returns AI-categorized tokens in accumulation.
    Pass inject_addresses to bypass discovery and run enrichment + categorization
    on specific contract addresses.
    """
    start = time.monotonic()

    if inject_addresses:
        logger.info("Screener: injected mode — %d addresses", len(inject_addresses))
        all_tokens = await _enrich_from_dexscreener(
            [a.lower() for a in inject_addresses]
        )
    else:
        # Step 1: Discovery
        logger.info("Screener: starting discovery")
        gecko_addresses = await _discover_geckoterminal_addresses()

        # Step 2: Enrich discovered addresses + keyword searches + profiles in parallel
        enriched, keyword_results, profile_results = await asyncio.gather(
            _enrich_from_dexscreener(gecko_addresses),
            _search_dexscreener_keywords(),
            _fetch_token_profiles(),
        )

        # Deduplicate by contract address
        seen: set[str] = set()
        all_tokens: list[TokenData] = []
        for token in enriched + keyword_results + profile_results:
            if token.contract_address not in seen:
                seen.add(token.contract_address)
                all_tokens.append(token)

        logger.info("Discovery complete: %d unique tokens before filters", len(all_tokens))

    # Step 3: Apply filters
    filtered = [t for t in all_tokens if _passes_filters(t)]
    logger.info("Post-filter: %d tokens (removed %d)", len(filtered), len(all_tokens) - len(filtered))

    # Step 4: Accumulation detection
    accum_tasks = [detect_accumulation(t) for t in filtered]
    accum_results = await asyncio.gather(*accum_tasks)
    for token, (is_accum, confidence) in zip(filtered, accum_results):
        token.in_accumulation = is_accum
        token.accumulation_confidence = confidence

    in_accum = [t for t in filtered if t.in_accumulation]
    logger.info("Accumulation check: %d / %d tokens flagged", len(in_accum), len(filtered))

    # Step 5: Categorize (use all filtered if injected, else only accumulation candidates)
    to_categorize = filtered if inject_addresses else in_accum
    categorized = await categorize_tokens(to_categorize)

    # Step 6: Persist all filtered tokens, pass through only AI category
    ai_tokens: list[TokenData] = []
    for token in categorized:
        await upsert_token(token)
        if token.category == "ai":
            ai_tokens.append(token)

    elapsed = time.monotonic() - start
    logger.info(
        "Screener complete in %.1fs: %d AI tokens (from %d categorized)",
        elapsed, len(ai_tokens), len(categorized),
    )
    return ai_tokens
