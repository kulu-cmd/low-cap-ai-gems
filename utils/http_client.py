"""
Async HTTP client with per-domain rate limiting and exponential backoff.
Rate limiting is enforced here, not in agents.
"""

import asyncio
import logging
from typing import Any

import httpx

from config.settings import (
    BASESCAN_RATE_LIMIT,
    CLAUDE_API_RATE_LIMIT,
    DEXSCREENER_RATE_LIMIT,
    GECKOTERMINAL_RATE_LIMIT,
    GITHUB_RATE_LIMIT,
    HTTP_TIMEOUT,
    MAX_RETRIES,
)

logger = logging.getLogger(__name__)

_DOMAIN_RATE_LIMITS: dict[str, float] = {
    "api.dexscreener.com": DEXSCREENER_RATE_LIMIT,
    "api.geckoterminal.com": GECKOTERMINAL_RATE_LIMIT,
    "api.basescan.org": BASESCAN_RATE_LIMIT,
    "api.anthropic.com": CLAUDE_API_RATE_LIMIT,
    "api.github.com": GITHUB_RATE_LIMIT,
}

# Per-domain asyncio.Lock + last-request timestamp for rate control
_domain_locks: dict[str, asyncio.Lock] = {}
_domain_last_request: dict[str, float] = {}


def _get_lock(domain: str) -> asyncio.Lock:
    if domain not in _domain_locks:
        _domain_locks[domain] = asyncio.Lock()
    return _domain_locks[domain]


def _min_interval(domain: str) -> float:
    rate = _DOMAIN_RATE_LIMITS.get(domain, 5)
    return 1.0 / rate


def _domain_from_url(url: str) -> str:
    part = url.split("://", 1)[1] if "://" in url else url
    return part.split("/")[0].split("?")[0]


async def _wait_for_rate_limit(domain: str) -> None:
    loop = asyncio.get_event_loop()
    lock = _get_lock(domain)
    async with lock:
        interval = _min_interval(domain)
        last = _domain_last_request.get(domain, 0.0)
        wait = interval - (loop.time() - last)
        if wait > 0:
            await asyncio.sleep(wait)
        _domain_last_request[domain] = loop.time()


async def get_json(
    url: str,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: float = HTTP_TIMEOUT,
) -> Any | None:
    domain = _domain_from_url(url)

    for attempt in range(MAX_RETRIES):
        await _wait_for_rate_limit(domain)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(url, params=params, headers=headers)
                response.raise_for_status()
                return response.json()

        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 429:
                backoff = 2 ** (attempt + 1)
                logger.warning(
                    "Rate limited on %s (attempt %d), backing off %ds",
                    domain, attempt + 1, backoff,
                )
                await asyncio.sleep(backoff)
                continue
            logger.error("HTTP %d from %s: %s", status, url, exc)
            return None

        except httpx.RequestError as exc:
            if attempt < MAX_RETRIES - 1:
                backoff = 2 ** attempt
                logger.warning(
                    "Request error on %s (attempt %d): %s — retrying in %ds",
                    url, attempt + 1, exc, backoff,
                )
                await asyncio.sleep(backoff)
            else:
                logger.error("Exhausted retries for %s: %s", url, exc)
                return None

    return None


async def post_json(
    url: str,
    body: dict,
    headers: dict | None = None,
    timeout: float = HTTP_TIMEOUT,
) -> Any | None:
    domain = _domain_from_url(url)

    for attempt in range(MAX_RETRIES):
        await _wait_for_rate_limit(domain)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(url, json=body, headers=headers)
                response.raise_for_status()
                return response.json()

        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 429:
                backoff = 2 ** (attempt + 1)
                logger.warning("Rate limited on %s, backing off %ds", domain, backoff)
                await asyncio.sleep(backoff)
                continue
            logger.error("HTTP %d from %s", status, url)
            return None

        except httpx.RequestError as exc:
            if attempt < MAX_RETRIES - 1:
                await asyncio.sleep(2 ** attempt)
            else:
                logger.error("Exhausted retries for %s: %s", url, exc)
                return None

    return None


async def head_check(url: str, timeout: float = 10.0) -> bool:
    """Return True if URL responds with 2xx or 3xx."""
    domain = _domain_from_url(url)
    await _wait_for_rate_limit(domain)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.head(url)
            return response.status_code < 400
    except Exception:
        return False


async def get_text(
    url: str,
    headers: dict | None = None,
    timeout: float = HTTP_TIMEOUT,
) -> str | None:
    domain = _domain_from_url(url)
    for attempt in range(MAX_RETRIES):
        await _wait_for_rate_limit(domain)
        try:
            async with httpx.AsyncClient(
                timeout=timeout, follow_redirects=True
            ) as client:
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                return response.text
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                await asyncio.sleep(2 ** (attempt + 1))
                continue
            return None
        except httpx.RequestError as exc:
            if attempt < MAX_RETRIES - 1:
                await asyncio.sleep(2 ** attempt)
            else:
                logger.warning("Failed to fetch text from %s: %s", url, exc)
                return None
    return None
