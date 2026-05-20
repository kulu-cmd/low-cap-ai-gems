import json
import logging
from pathlib import Path

import aiosqlite

from config.settings import DB_PATH
from utils.models import OnchainData, ResearchData, TokenData

logger = logging.getLogger(__name__)

_CREATE_TOKENS = """
CREATE TABLE IF NOT EXISTS tokens (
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
    pair_created_at INTEGER,
    category TEXT,
    category_confidence REAL,
    in_accumulation INTEGER DEFAULT 0,
    first_seen_at TEXT DEFAULT (datetime('now')),
    last_updated_at TEXT DEFAULT (datetime('now')),
    status TEXT DEFAULT 'screened'
);
"""

_CREATE_RESEARCH_SCORES = """
CREATE TABLE IF NOT EXISTS research_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_address TEXT NOT NULL REFERENCES tokens(contract_address),
    website_exists INTEGER,
    docs_exists INTEGER,
    docs_quality_score REAL,
    twitter_exists INTEGER,
    twitter_followers INTEGER,
    twitter_activity_score REAL,
    telegram_exists INTEGER,
    telegram_members INTEGER,
    github_exists INTEGER,
    github_repos INTEGER,
    github_commits_30d INTEGER,
    github_contributors INTEGER,
    github_score REAL,
    catalyst_notes TEXT,
    catalyst_score REAL,
    claude_summary TEXT,
    total_research_score REAL,
    scored_at TEXT DEFAULT (datetime('now'))
);
"""

_CREATE_ONCHAIN_SCORES = """
CREATE TABLE IF NOT EXISTS onchain_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_address TEXT NOT NULL REFERENCES tokens(contract_address),
    total_holders INTEGER,
    top10_concentration REAL,
    top20_concentration REAL,
    herfindahl_index REAL,
    deployer_address TEXT,
    deployer_still_holding INTEGER,
    deployer_pct REAL,
    suspected_insider_wallets INTEGER,
    insider_total_pct REAL,
    bundle_flags TEXT,
    lp_locked INTEGER,
    lp_lock_duration_days INTEGER,
    lp_lock_pct REAL,
    contract_verified INTEGER,
    contract_renounced INTEGER,
    honeypot_risk INTEGER,
    total_onchain_score REAL,
    scored_at TEXT DEFAULT (datetime('now'))
);
"""

_CREATE_ALERTS = """
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_address TEXT NOT NULL REFERENCES tokens(contract_address),
    composite_score REAL,
    research_score REAL,
    onchain_score REAL,
    alert_type TEXT,
    message_text TEXT,
    sent_at TEXT DEFAULT (datetime('now')),
    telegram_message_id TEXT,
    user_verdict TEXT
);
"""


async def init_db(db_path: str = DB_PATH) -> None:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(db_path) as db:
        await db.execute(_CREATE_TOKENS)
        await db.execute(_CREATE_RESEARCH_SCORES)
        await db.execute(_CREATE_ONCHAIN_SCORES)
        await db.execute(_CREATE_ALERTS)
        await db.commit()
    logger.info("Database initialized at %s", db_path)


async def upsert_token(token: TokenData, db_path: str = DB_PATH) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO tokens (
                contract_address, chain, symbol, name, pair_address, dex,
                fdv, market_cap, liquidity_usd, volume_24h, price_usd,
                pair_created_at, category, category_confidence, in_accumulation
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(contract_address) DO UPDATE SET
                fdv                 = excluded.fdv,
                market_cap          = excluded.market_cap,
                liquidity_usd       = excluded.liquidity_usd,
                volume_24h          = excluded.volume_24h,
                price_usd           = excluded.price_usd,
                pair_address        = COALESCE(excluded.pair_address, pair_address),
                category            = COALESCE(excluded.category, category),
                category_confidence = COALESCE(excluded.category_confidence, category_confidence),
                in_accumulation     = excluded.in_accumulation,
                last_updated_at     = datetime('now')
            """,
            (
                token.contract_address,
                token.chain,
                token.symbol,
                token.name,
                token.pair_address,
                token.dex,
                token.fdv,
                token.market_cap,
                token.liquidity_usd,
                token.volume_24h,
                token.price_usd,
                token.pair_created_at,
                token.category,
                token.category_confidence,
                1 if token.in_accumulation else 0,
            ),
        )
        await db.commit()


async def get_tokens_for_research(db_path: str = DB_PATH) -> list[dict]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT * FROM tokens
            WHERE status = 'screened'
              AND category = 'ai'
              AND contract_address NOT IN (
                  SELECT contract_address FROM research_scores
                  WHERE scored_at > datetime('now', '-24 hours')
              )
            ORDER BY fdv DESC
            """
        ) as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def get_tokens_for_onchain(
    research_threshold: float, db_path: str = DB_PATH
) -> list[dict]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT t.*, rs.total_research_score
            FROM tokens t
            JOIN research_scores rs ON t.contract_address = rs.contract_address
            WHERE t.status = 'researching'
              AND rs.total_research_score >= ?
              AND t.contract_address NOT IN (
                  SELECT contract_address FROM onchain_scores
                  WHERE scored_at > datetime('now', '-24 hours')
              )
            ORDER BY rs.total_research_score DESC
            """,
            (research_threshold,),
        ) as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def save_research_score(data: ResearchData, db_path: str = DB_PATH) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO research_scores (
                contract_address, website_exists, docs_exists, docs_quality_score,
                twitter_exists, twitter_followers, twitter_activity_score,
                telegram_exists, telegram_members, github_exists, github_repos,
                github_commits_30d, github_contributors, github_score,
                catalyst_notes, catalyst_score, claude_summary, total_research_score
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.contract_address,
                1 if data.website_exists else 0,
                1 if data.docs_exists else 0,
                data.docs_quality_score,
                1 if data.twitter_exists else 0,
                data.twitter_followers,
                data.twitter_activity_score,
                1 if data.telegram_exists else 0,
                data.telegram_members,
                1 if data.github_exists else 0,
                data.github_repos,
                data.github_commits_30d,
                data.github_contributors,
                data.github_score,
                json.dumps(data.catalyst_notes),
                data.catalyst_score,
                data.claude_summary,
                data.total_research_score,
            ),
        )
        await db.execute(
            "UPDATE tokens SET status = 'researching' WHERE contract_address = ?",
            (data.contract_address,),
        )
        await db.commit()
    logger.info(
        "Research score saved: %s score=%.1f",
        data.contract_address,
        data.total_research_score,
    )


async def save_onchain_score(data: OnchainData, db_path: str = DB_PATH) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO onchain_scores (
                contract_address, total_holders, top10_concentration, top20_concentration,
                herfindahl_index, deployer_address, deployer_still_holding, deployer_pct,
                suspected_insider_wallets, insider_total_pct, bundle_flags,
                lp_locked, lp_lock_duration_days, lp_lock_pct,
                contract_verified, contract_renounced, honeypot_risk, total_onchain_score
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.contract_address,
                data.total_holders,
                data.top10_concentration,
                data.top20_concentration,
                data.herfindahl_index,
                data.deployer_address,
                1 if data.deployer_still_holding else 0,
                data.deployer_pct,
                data.suspected_insider_wallets,
                data.insider_total_pct,
                json.dumps(data.bundle_flags),
                1 if data.lp_locked else 0,
                data.lp_lock_duration_days,
                data.lp_lock_pct,
                1 if data.contract_verified else 0,
                1 if data.contract_renounced else 0,
                1 if data.honeypot_risk else 0,
                data.total_onchain_score,
            ),
        )
        await db.execute(
            "UPDATE tokens SET status = 'analyzed' WHERE contract_address = ?",
            (data.contract_address,),
        )
        await db.commit()
    logger.info(
        "On-chain score saved: %s score=%.1f",
        data.contract_address,
        data.total_onchain_score,
    )


async def save_alert(
    contract_address: str,
    composite_score: float,
    research_score: float,
    onchain_score: float,
    alert_type: str,
    message_text: str,
    telegram_message_id: str | None = None,
    db_path: str = DB_PATH,
) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO alerts (
                contract_address, composite_score, research_score, onchain_score,
                alert_type, message_text, telegram_message_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                contract_address,
                composite_score,
                research_score,
                onchain_score,
                alert_type,
                message_text,
                telegram_message_id,
            ),
        )
        await db.execute(
            "UPDATE tokens SET status = 'alerted' WHERE contract_address = ?",
            (contract_address,),
        )
        await db.commit()


async def was_recently_alerted(
    contract_address: str, hours: int = 24, db_path: str = DB_PATH
) -> bool:
    async with aiosqlite.connect(db_path) as db:
        async with db.execute(
            """
            SELECT COUNT(*) FROM alerts
            WHERE contract_address = ?
              AND sent_at > datetime('now', ? || ' hours')
            """,
            (contract_address, f"-{hours}"),
        ) as cursor:
            row = await cursor.fetchone()
            return bool(row and row[0] > 0)


async def get_token(
    contract_address: str, db_path: str = DB_PATH
) -> dict | None:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM tokens WHERE contract_address = ?", (contract_address,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None
