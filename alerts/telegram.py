"""
Telegram alerter — formats and sends gem alerts.
Logs all alerts to the alerts table.
"""

import json
import logging

from telegram import Bot
from telegram.error import TelegramError

from config.settings import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from storage.db import save_alert
from utils.helpers import days_since, format_usd

logger = logging.getLogger(__name__)


def format_message(
    token: dict,
    research_score: float,
    onchain_score: float,
    composite_score: float,
    alert_type: str,
    claude_summary: str,
    bundle_flags: list[dict],
) -> str:
    symbol = token.get("symbol", "?")
    name = token.get("name", "?")
    addr = token.get("contract_address", "?")
    fdv = format_usd(token.get("fdv"))
    liquidity = format_usd(token.get("liquidity_usd"))
    volume = format_usd(token.get("volume_24h"))
    age = days_since(token.get("pair_created_at"))
    age_str = f"{age}d" if age is not None else "?"
    website = token.get("website_url") or "N/A"
    twitter = token.get("twitter_handle") or "N/A"

    conviction_label = "HIGH CONVICTION GEM" if alert_type == "HIGH_CONVICTION" else "WORTH A LOOK"
    conviction_emoji = "GREEN" if alert_type == "HIGH_CONVICTION" else "YELLOW"

    basescan_url = f"https://basescan.org/token/{addr}"
    dexscreener_url = f"https://dexscreener.com/base/{addr}"

    flags_summary = "None" if not bundle_flags else "; ".join(
        f.get("type", "unknown") for f in bundle_flags[:3]
    )

    summary_text = ""
    if claude_summary:
        try:
            parsed = json.loads(claude_summary)
            summary_text = parsed.get("summary", claude_summary)
        except (json.JSONDecodeError, TypeError):
            summary_text = claude_summary[:400]

    return f"""BASE GEM ALERT — {symbol} ({name}) — {conviction_label}

Scores
  Research:  {research_score:.0f}/100
  On-chain:  {onchain_score:.0f}/100
  Composite: {composite_score:.0f}/100

Market Data
  FDV: {fdv}
  Liquidity: {liquidity}
  24h Vol: {volume}
  Age: {age_str}

Links
  DexScreener: {dexscreener_url}
  Contract: {basescan_url}
  Website: {website}
  Twitter: {twitter}

Summary
{summary_text}

Flags: {flags_summary}"""


async def send_alert(
    token: dict,
    research_score: float,
    onchain_score: float,
    composite_score: float,
    alert_type: str,
    claude_summary: str,
    bundle_flags: list[dict],
    dry_run: bool = False,
) -> None:
    addr = token.get("contract_address", "?")
    message = format_message(
        token=token,
        research_score=research_score,
        onchain_score=onchain_score,
        composite_score=composite_score,
        alert_type=alert_type,
        claude_summary=claude_summary,
        bundle_flags=bundle_flags,
    )

    telegram_message_id: str | None = None

    if dry_run:
        logger.info("DRY RUN alert for %s (%s):\n%s", addr, token.get("symbol"), message)
        print("\n" + "=" * 60)
        print(message)
        print("=" * 60 + "\n")
    else:
        if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
            logger.error(
                "Cannot send Telegram alert: missing bot token or chat ID"
            )
        else:
            try:
                bot = Bot(token=TELEGRAM_BOT_TOKEN)
                sent = await bot.send_message(
                    chat_id=TELEGRAM_CHAT_ID,
                    text=message,
                )
                telegram_message_id = str(sent.message_id)
                logger.info(
                    "Telegram alert sent for %s: message_id=%s",
                    addr, telegram_message_id,
                )
            except TelegramError as exc:
                logger.error("Telegram send failed for %s: %s", addr, exc)

    await save_alert(
        contract_address=addr,
        composite_score=composite_score,
        research_score=research_score,
        onchain_score=onchain_score,
        alert_type=alert_type,
        message_text=message,
        telegram_message_id=telegram_message_id,
    )
