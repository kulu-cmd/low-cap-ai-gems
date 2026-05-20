"""
Pipeline orchestrator. Runs all four stages in sequence.

Usage:
    python pipeline.py                    # full run, send Telegram alerts
    python pipeline.py --dry-run          # full run, print alerts to console
    python pipeline.py --inject 0xABC,0xDEF  # bypass discovery, DD on specific addresses
    python pipeline.py --inject 0xABC --dry-run
"""

import argparse
import asyncio
import logging
import time

from agents.onchain import run_onchain
from agents.researcher import run_researcher
from agents.screener import run_screener
from alerts.telegram import send_alert
from config.settings import DB_PATH, RESEARCH_THRESHOLD
from scoring.composite import compute as composite_score
from scoring.composite import should_alert
from storage.db import get_token, get_tokens_for_onchain, get_tokens_for_research, init_db
from utils.helpers import configure_logging

logger = logging.getLogger(__name__)


async def run_pipeline(
    dry_run: bool = False,
    inject_addresses: list[str] | None = None,
) -> None:
    pipeline_start = time.monotonic()
    logger.info(
        "Pipeline starting — dry_run=%s, inject=%s",
        dry_run, inject_addresses,
    )

    # Stage 0: Init DB
    await init_db(DB_PATH)

    # Stage 1: Screener
    stage_start = time.monotonic()
    ai_tokens = await run_screener(inject_addresses=inject_addresses)
    logger.info(
        "[Stage 1 Screener] %.1fs — %d AI tokens discovered",
        time.monotonic() - stage_start, len(ai_tokens),
    )

    if not ai_tokens:
        logger.info("No AI tokens found — pipeline complete")
        return

    # Stage 2: Research DD
    stage_start = time.monotonic()
    tokens_for_research = await get_tokens_for_research(DB_PATH)
    logger.info(
        "[Stage 2 Research] Starting DD on %d tokens (threshold=%.0f)",
        len(tokens_for_research), RESEARCH_THRESHOLD,
    )
    research_results = await run_researcher(tokens_for_research)
    logger.info(
        "[Stage 2 Research] %.1fs — %d tokens scored",
        time.monotonic() - stage_start, len(research_results),
    )

    # Stage 3: On-chain DD (only tokens above research threshold)
    stage_start = time.monotonic()
    tokens_for_onchain = await get_tokens_for_onchain(RESEARCH_THRESHOLD, DB_PATH)
    logger.info(
        "[Stage 3 On-chain] Starting DD on %d tokens (above research threshold)",
        len(tokens_for_onchain),
    )
    onchain_results = await run_onchain(tokens_for_onchain)
    logger.info(
        "[Stage 3 On-chain] %.1fs — %d tokens scored",
        time.monotonic() - stage_start, len(onchain_results),
    )

    # Stage 4: Composite scoring + alerts
    stage_start = time.monotonic()
    alert_count = 0

    for onchain_data in onchain_results:
        addr = onchain_data.contract_address

        # Get matching research score
        research_data = next(
            (r for r in research_results if r.contract_address == addr), None
        )
        if research_data is None:
            logger.warning("No research data found for %s, skipping alert", addr)
            continue

        final_score = composite_score(
            research_data.total_research_score, onchain_data.total_onchain_score
        )
        alert_type = should_alert(final_score, onchain_data.total_onchain_score)

        token = await get_token(addr, DB_PATH)
        if not token:
            continue

        logger.info(
            "Score: %s (%s) research=%.1f onchain=%.1f composite=%.1f alert=%s",
            addr, token.get("symbol", "?"),
            research_data.total_research_score,
            onchain_data.total_onchain_score,
            final_score,
            alert_type or "none",
        )

        if alert_type:
            alert_count += 1
            await send_alert(
                token=token,
                research_score=research_data.total_research_score,
                onchain_score=onchain_data.total_onchain_score,
                composite_score=final_score,
                alert_type=alert_type,
                claude_summary=research_data.claude_summary,
                bundle_flags=onchain_data.bundle_flags,
                dry_run=dry_run,
            )

    elapsed_total = time.monotonic() - pipeline_start
    logger.info(
        "[Stage 4 Scoring] %.1fs — %d alerts sent",
        time.monotonic() - stage_start, alert_count,
    )
    logger.info(
        "Pipeline complete in %.1fs total — %d alerts",
        elapsed_total, alert_count,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Base Gem Scanner pipeline")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run full pipeline but print alerts to console instead of Telegram",
    )
    parser.add_argument(
        "--inject",
        type=str,
        default=None,
        help="Comma-separated contract addresses to inject (bypass discovery)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable DEBUG logging",
    )
    args = parser.parse_args()

    configure_logging(logging.DEBUG if args.debug else logging.INFO)

    inject_addresses = None
    if args.inject:
        inject_addresses = [a.strip() for a in args.inject.split(",") if a.strip()]

    asyncio.run(
        run_pipeline(dry_run=args.dry_run, inject_addresses=inject_addresses)
    )


if __name__ == "__main__":
    main()
