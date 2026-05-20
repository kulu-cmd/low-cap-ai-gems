import logging
import time
from datetime import datetime, timezone


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def format_usd(value: float | None) -> str:
    if value is None:
        return "N/A"
    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"${value / 1_000:.1f}K"
    return f"${value:.2f}"


def days_since(unix_ts: int | None) -> int | None:
    if unix_ts is None:
        return None
    ts = unix_ts / 1000 if unix_ts > 1e10 else unix_ts  # handle ms vs s
    delta = time.time() - ts
    return int(delta / 86400)


def truncate(text: str, max_len: int = 500) -> str:
    return text[:max_len] + "..." if len(text) > max_len else text


def extract_twitter_handle(url: str) -> str | None:
    """Extract @handle from a Twitter/X URL."""
    url = url.rstrip("/")
    for prefix in ("https://twitter.com/", "https://x.com/", "http://twitter.com/", "http://x.com/"):
        if url.startswith(prefix):
            handle = url[len(prefix):].split("/")[0].split("?")[0]
            return handle if handle else None
    return None


def extract_domain(url: str) -> str:
    if "://" in url:
        url = url.split("://", 1)[1]
    return url.split("/")[0].split("?")[0]
