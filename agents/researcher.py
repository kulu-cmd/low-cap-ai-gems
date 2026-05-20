"""
Stage 2: Research due diligence on AI-categorized tokens.
Website, docs, GitHub, socials, catalysts, Claude synthesis.
"""

import asyncio
import json
import logging
import re
import time
from urllib.parse import urljoin, urlparse

import anthropic

from config.settings import (
    ANTHROPIC_API_KEY,
    CLAUDE_MODEL,
    GITHUB_BASE,
    GITHUB_TOKEN,
    WEIGHT_CATALYST,
    WEIGHT_DOCS,
    WEIGHT_GITHUB,
    WEIGHT_SOCIAL,
)
from storage.db import save_research_score
from utils import http_client
from utils.helpers import extract_twitter_handle, truncate
from utils.models import ResearchData

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Website & Docs Check
# ---------------------------------------------------------------------------

async def check_website_and_docs(website_url: str | None) -> tuple[bool, bool, float, str]:
    """
    Returns (website_exists, docs_exists, docs_quality_score_0_10, scraped_text).
    Scoring: exists(2) + technical_content(3) + roadmap(2) + tokenomics(2) + professional(1).
    """
    if not website_url:
        return False, False, 0.0, ""

    exists = await http_client.head_check(website_url)
    if not exists:
        return False, False, 0.0, ""

    text = await http_client.get_text(website_url) or ""
    clean_text = re.sub(r"<[^>]+>", " ", text)
    clean_text = " ".join(clean_text.split())
    lower_text = clean_text.lower()

    score = 2.0  # exists

    # Technical content signals
    tech_signals = ["algorithm", "model", "inference", "neural", "training", "protocol",
                    "architecture", "blockchain", "smart contract", "token", "api", "sdk"]
    if sum(1 for s in tech_signals if s in lower_text) >= 3:
        score += 3.0

    # Roadmap
    if any(w in lower_text for w in ["roadmap", "q1", "q2", "q3", "q4", "milestone", "phase"]):
        score += 2.0

    # Tokenomics
    if any(w in lower_text for w in ["tokenomics", "supply", "allocation", "vesting", "distribution"]):
        score += 2.0

    # Professional presentation (decent length, no obvious scam phrases)
    scam_phrases = ["guaranteed profit", "100x", "get rich", "pump"]
    if len(clean_text) > 500 and not any(p in lower_text for p in scam_phrases):
        score += 1.0

    # Check for docs links
    docs_exists = False
    docs_patterns = ["/docs", "/whitepaper", "gitbook", "/documentation", "/wiki", "litepaper"]
    if any(p in lower_text for p in docs_patterns):
        docs_exists = True
        # Try to fetch actual docs page for more signal
        for pattern in ["/docs", "/documentation"]:
            docs_url = urljoin(website_url, pattern)
            docs_text = await http_client.get_text(docs_url)
            if docs_text and len(docs_text) > 1000:
                clean_text += " " + re.sub(r"<[^>]+>", " ", docs_text)[:2000]
                break

    return True, docs_exists, min(score, 10.0), truncate(clean_text, 3000)


# ---------------------------------------------------------------------------
# GitHub Analysis
# ---------------------------------------------------------------------------

async def check_github(token_name: str, symbol: str) -> tuple[float, dict]:
    """
    Search GitHub for repos related to this token.
    Returns (score_0_10, raw_data_dict).
    Scoring: exists(2) + >10 commits/30d(3) + >1 contributor(2) + recent commit(3).
    """
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    query = f"{token_name} {symbol}".replace(" ", "+")
    search_data = await http_client.get_json(
        f"{GITHUB_BASE}/search/repositories",
        params={"q": query, "sort": "updated", "per_page": 5},
        headers=headers,
    )

    raw: dict = {
        "repos": 0,
        "commits_30d": 0,
        "contributors": 0,
        "last_commit_days_ago": None,
    }

    if not search_data or not search_data.get("items"):
        return 0.0, raw

    items = search_data["items"]
    raw["repos"] = len(items)
    score = 2.0  # repo exists

    # Use the most recently updated repo
    repo = items[0]
    full_name = repo.get("full_name", "")

    # Commit activity (last 30 days) via stats endpoint
    stats = await http_client.get_json(
        f"{GITHUB_BASE}/repos/{full_name}/stats/commit_activity",
        headers=headers,
    )
    if stats and isinstance(stats, list):
        recent_weeks = stats[-4:] if len(stats) >= 4 else stats
        commits_30d = sum(w.get("total", 0) for w in recent_weeks)
        raw["commits_30d"] = commits_30d
        if commits_30d > 10:
            score += 3.0
        elif commits_30d > 3:
            score += 1.5

    # Contributors
    contributors = await http_client.get_json(
        f"{GITHUB_BASE}/repos/{full_name}/contributors",
        params={"per_page": 10},
        headers=headers,
    )
    if contributors and isinstance(contributors, list):
        raw["contributors"] = len(contributors)
        if len(contributors) > 1:
            score += 2.0

    # Last commit recency
    last_push = repo.get("pushed_at", "")
    if last_push:
        import time as _time
        from datetime import datetime as _dt
        try:
            pushed_ts = _dt.fromisoformat(last_push.replace("Z", "+00:00")).timestamp()
            days_ago = (_time.time() - pushed_ts) / 86400
            raw["last_commit_days_ago"] = int(days_ago)
            if days_ago < 7:
                score += 3.0
            elif days_ago < 30:
                score += 1.5
        except ValueError:
            pass

    return min(score, 10.0), raw


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

async def find_telegram(website_url: str | None, scraped_text: str = "") -> tuple[bool, int]:
    """
    Find Telegram group from website. Returns (exists, member_count).
    Member count requires scraping the Telegram page — best-effort.
    """
    text_to_scan = scraped_text.lower()

    tg_pattern = re.compile(r"https?://(?:t\.me|telegram\.me)/([a-zA-Z0-9_]{5,})")
    match = tg_pattern.search(text_to_scan)
    if not match:
        return False, 0

    tg_url = match.group(0)
    tg_page = await http_client.get_text(tg_url)
    if not tg_page:
        return True, 0

    # Try to extract member count from Telegram preview page
    member_pattern = re.compile(r"([\d,]+)\s+(?:members|subscribers)", re.IGNORECASE)
    member_match = member_pattern.search(tg_page)
    if member_match:
        count_str = member_match.group(1).replace(",", "")
        try:
            return True, int(count_str)
        except ValueError:
            pass
    return True, 0


# ---------------------------------------------------------------------------
# Twitter Scoring
# TODO(opus): Implement real Twitter signal extraction.
# See skills/senior-helper/sessions/twitter-scoring.md once delegated.
# Isolated as a swappable function per CLAUDE.md Known Fragilities #2.
# ---------------------------------------------------------------------------

async def score_twitter(
    token_name: str,
    twitter_handle: str | None,
    website_url: str | None,
) -> tuple[float, dict]:
    """
    Score Twitter presence 0-10. Returns (score, raw_data_dict).
    MVP: account existence + follower count tiers.
    Will be upgraded with engagement metrics in a future iteration.
    """
    raw: dict = {"handle": twitter_handle, "followers": 0, "account_exists": False}

    if not twitter_handle:
        # Try to find Twitter handle from website
        if website_url:
            text = await http_client.get_text(website_url)
            if text:
                tw_pattern = re.compile(
                    r"https?://(?:twitter\.com|x\.com)/([a-zA-Z0-9_]{1,50})"
                )
                match = tw_pattern.search(text)
                if match:
                    twitter_handle = match.group(1)
                    raw["handle"] = twitter_handle

    if not twitter_handle:
        return 0.0, raw

    # MVP: check if Nitter or Twitter page exists and extract follower count
    # Using Nitter as a free proxy (may be unreliable)
    nitter_url = f"https://nitter.net/{twitter_handle}"
    page_text = await http_client.get_text(nitter_url)

    if not page_text or "User not found" in page_text or len(page_text) < 500:
        # Fallback: assume account exists if handle was found in website
        raw["account_exists"] = bool(twitter_handle)
        score = 2.0 if twitter_handle else 0.0
        return score, raw

    raw["account_exists"] = True
    score = 2.0  # account exists

    # Extract follower count
    follower_pattern = re.compile(r"([\d,]+)\s*Followers", re.IGNORECASE)
    match = follower_pattern.search(page_text)
    if match:
        try:
            followers = int(match.group(1).replace(",", ""))
            raw["followers"] = followers
            if followers >= 10_000:
                score += 6.0
            elif followers >= 2_000:
                score += 4.0
            elif followers >= 500:
                score += 2.0
        except ValueError:
            pass

    # Account age signal (crude — Nitter may show join date)
    if "Joined" in page_text:
        score += 2.0  # account has history

    return min(score, 10.0), raw


# ---------------------------------------------------------------------------
# Catalyst Extraction
# TODO(opus): Implement structured catalyst extraction from scraped content.
# See skills/senior-helper/sessions/catalyst-extraction.md once delegated.
# ---------------------------------------------------------------------------

async def extract_catalysts(
    scraped_text: str, token_symbol: str
) -> tuple[list[dict], float]:
    """
    Extract upcoming catalysts from scraped web content.
    Returns (catalysts_list, catalyst_score_0_10).

    Catalyst dict: {type, description, timeline_days (None if unknown), confidence}
    """
    if not scraped_text or not ANTHROPIC_API_KEY:
        return [], 0.0

    client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
    prompt = f"""Extract upcoming catalysts for the crypto token {token_symbol} from this text.
Look for: mainnet launches, product releases, exchange listings, protocol integrations, token events, partnerships, funding.
Ignore vague marketing language ("coming soon", "exciting updates", "stay tuned").

Text:
{truncate(scraped_text, 2000)}

Respond with JSON only:
{{"catalysts": [{{"type": "listing|launch|partnership|funding|other", "description": "...", "timeline_days": <int or null>, "confidence": <0.0-1.0>}}], "score": <0-10>}}
Rules: score=5 for catalyst within 30d, score=3 within 90d, score=1 vague timeline, score=0 none found."""

    try:
        message = await client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        content = message.content[0].text.strip()
        # Strip markdown fences if present
        content = re.sub(r"^```(?:json)?\n?", "", content)
        content = re.sub(r"\n?```$", "", content)
        parsed = json.loads(content)
        catalysts = parsed.get("catalysts", [])
        score = float(parsed.get("score", 0.0))
        return catalysts, min(score, 10.0)
    except Exception as exc:
        logger.warning("Catalyst extraction failed for %s: %s", token_symbol, exc)
        return [], 0.0


# ---------------------------------------------------------------------------
# Research Synthesis (Claude API)
# TODO(opus): Replace prompt with delegation output from session research-synthesis-prompt.
# ---------------------------------------------------------------------------

_SYNTHESIS_PROMPT = """You are reviewing a micro-cap AI token for investment due diligence. Be skeptical by default.

Token: {symbol} ({name})
Website: {website_url}

Research data:
- Docs quality score: {docs_quality}/10
- GitHub score: {github_score}/10 (repos: {github_repos}, commits/30d: {commits_30d}, contributors: {contributors})
- Twitter score: {twitter_score}/10 (followers: {twitter_followers})
- Telegram members: {telegram_members}
- Catalyst score: {catalyst_score}/10

Catalyst notes: {catalyst_notes}

Check for manipulation: fake GitHub (many commits, 1 contributor, no issues/PRs), purchased followers,
AI-generated whitepaper with no technical depth, buzzword marketing with no product.

Respond with JSON only:
{{"legitimacy_score": <1-10>, "team_competence": <1-10>, "pmf_score": <1-10>,
  "red_flags": ["..."], "summary": "<2-3 sentence skeptical assessment>"}}"""


async def synthesize_research(data: ResearchData, token: dict) -> str:
    """
    Claude API synthesis of all research signals.
    Returns claude_summary string (JSON from Claude, stored as-is).
    """
    if not ANTHROPIC_API_KEY:
        return ""

    client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
    prompt = _SYNTHESIS_PROMPT.format(
        symbol=token.get("symbol", "?"),
        name=token.get("name", "?"),
        website_url=token.get("website_url", "N/A"),
        docs_quality=data.docs_quality_score,
        github_score=data.github_score,
        github_repos=data.github_repos,
        commits_30d=data.github_commits_30d,
        contributors=data.github_contributors,
        twitter_score=data.twitter_activity_score,
        twitter_followers=data.twitter_followers,
        telegram_members=data.telegram_members,
        catalyst_score=data.catalyst_score,
        catalyst_notes=json.dumps(data.catalyst_notes[:3]) if data.catalyst_notes else "none",
    )

    try:
        message = await client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text.strip()
    except Exception as exc:
        logger.warning(
            "Research synthesis failed for %s: %s",
            data.contract_address, exc,
        )
        return ""


# ---------------------------------------------------------------------------
# Research scoring formula (from CLAUDE.md)
# ---------------------------------------------------------------------------

def compute_research_score(data: ResearchData) -> float:
    from config.settings import WEIGHT_DOCS, WEIGHT_SOCIAL, WEIGHT_GITHUB, WEIGHT_CATALYST
    return (
        data.docs_quality_score * WEIGHT_DOCS
        + data.twitter_activity_score * WEIGHT_SOCIAL
        + data.github_score * WEIGHT_GITHUB
        + data.catalyst_score * WEIGHT_CATALYST
    )


# ---------------------------------------------------------------------------
# Main researcher entry point
# ---------------------------------------------------------------------------

async def run_researcher(tokens: list[dict]) -> list[ResearchData]:
    """Run research DD on a list of token dicts from the DB."""
    start = time.monotonic()
    results: list[ResearchData] = []

    for token in tokens:
        addr = token["contract_address"]
        symbol = token.get("symbol", "?")
        logger.info("Researching %s (%s)", addr, symbol)

        data = ResearchData(contract_address=addr)

        # Website & docs
        website_url = token.get("website_url")
        (
            data.website_exists,
            data.docs_exists,
            data.docs_quality_score,
            scraped_text,
        ) = await check_website_and_docs(website_url)

        # GitHub (run concurrently with Twitter + Telegram)
        github_task = check_github(token.get("name", symbol), symbol)
        twitter_task = score_twitter(
            token.get("name", symbol),
            token.get("twitter_handle"),
            website_url,
        )
        telegram_task = find_telegram(website_url, scraped_text)

        (github_result, twitter_result, telegram_result) = await asyncio.gather(
            github_task, twitter_task, telegram_task
        )

        data.github_score, github_raw = github_result
        data.github_repos = github_raw.get("repos", 0)
        data.github_commits_30d = github_raw.get("commits_30d", 0)
        data.github_contributors = github_raw.get("contributors", 0)
        data.github_exists = data.github_repos > 0

        data.twitter_activity_score, twitter_raw = twitter_result
        data.twitter_followers = twitter_raw.get("followers", 0)
        data.twitter_exists = twitter_raw.get("account_exists", False)

        data.telegram_exists, data.telegram_members = telegram_result

        # Catalyst extraction
        data.catalyst_notes, data.catalyst_score = await extract_catalysts(
            scraped_text, symbol
        )

        # Claude synthesis
        data.claude_summary = await synthesize_research(data, token)

        # Final score
        data.total_research_score = compute_research_score(data)

        logger.info(
            "Research done: %s (%s) score=%.1f",
            addr, symbol, data.total_research_score,
        )

        await save_research_score(data)
        results.append(data)

    elapsed = time.monotonic() - start
    logger.info(
        "Researcher complete in %.1fs: %d tokens scored", elapsed, len(results)
    )
    return results
