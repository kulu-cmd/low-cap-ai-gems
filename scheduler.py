"""
Scheduler — runs the pipeline on a configurable interval.

Usage:
    python scheduler.py              # start scheduled runner
    python scheduler.py --run-now   # run once immediately, then start schedule
    python scheduler.py --dry-run   # schedule with dry-run mode
"""

import argparse
import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from config.settings import SCAN_INTERVAL_HOURS
from pipeline import run_pipeline
from utils.helpers import configure_logging

logger = logging.getLogger(__name__)


async def _scheduled_run(dry_run: bool) -> None:
    logger.info("Scheduled run starting")
    try:
        await run_pipeline(dry_run=dry_run)
    except Exception as exc:
        logger.error("Pipeline run failed: %s", exc, exc_info=True)


async def start_scheduler(dry_run: bool = False, run_now: bool = False) -> None:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _scheduled_run,
        trigger=IntervalTrigger(hours=SCAN_INTERVAL_HOURS),
        args=[dry_run],
        id="pipeline_run",
        name=f"Base Gem Scanner (every {SCAN_INTERVAL_HOURS}h)",
        replace_existing=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler started — pipeline runs every %dh", SCAN_INTERVAL_HOURS
    )

    if run_now:
        logger.info("Running immediately on startup")
        await _scheduled_run(dry_run)

    # Keep the event loop alive
    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopping")
        scheduler.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description="Base Gem Scanner scheduler")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--run-now",
        action="store_true",
        help="Run one pipeline cycle immediately before entering schedule",
    )
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    configure_logging(logging.DEBUG if args.debug else logging.INFO)
    asyncio.run(start_scheduler(dry_run=args.dry_run, run_now=args.run_now))


if __name__ == "__main__":
    main()
