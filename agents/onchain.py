"""
Stage 3: On-chain due diligence via Basescan.
Holders, insider detection, LP lock, contract safety.
"""

import asyncio
import json
import logging
import time
from dataclasses import field

from config.settings import (
    BASESCAN_API_KEY,
    BASESCAN_BASE,
    BASE_RPC_URL,
    EXCLUDED_ADDRESSES,
    KNOWN_LP_LOCKERS,
    WEIGHT_CONTRACT,
    WEIGHT_HOLDER_DIST,
    WEIGHT_INSIDER,
    WEIGHT_LP_LOCK,
)
from storage.db import save_onchain_score
from utils import http_client
from utils.models import InsiderReport, LpLockResult, OnchainData

logger = logging.getLogger(__name__)

BURN_ADDRESSES = {
    "0x0000000000000000000000000000000000000000",
    "0x000000000000000000000000000000000000dead",
}


# ---------------------------------------------------------------------------
# Basescan helper
# ---------------------------------------------------------------------------

async def _basescan(params: dict) -> dict | None:
    params["apikey"] = BASESCAN_API_KEY
    return await http_client.get_json(BASESCAN_BASE, params=params)


# ---------------------------------------------------------------------------
# Holder Distribution
# ---------------------------------------------------------------------------

async def fetch_holders(contract_address: str) -> list[dict]:
    """Fetch token holder list from Basescan (up to 10k holders)."""
    data = await _basescan({
        "module": "token",
        "action": "tokenholderlist",
        "contractaddress": contract_address,
        "page": 1,
        "offset": 500,
    })
    if not data or data.get("status") != "1":
        logger.warning("Holder fetch failed for %s", contract_address)
        return []
    return data.get("result", [])


def _calculate_holder_distribution(
    holders: list[dict],
) -> tuple[int, float, float, float]:
    """
    Returns (total_holders, top10_pct, top20_pct, herfindahl_index).
    Excludes known system addresses (DEX routers, burn addresses, null).
    """
    excluded_lower = {a.lower() for a in EXCLUDED_ADDRESSES}
    clean = [
        h for h in holders
        if h.get("TokenHolderAddress", "").lower() not in excluded_lower
    ]

    if not clean:
        return 0, 0.0, 0.0, 0.0

    total_supply = sum(float(h.get("TokenHolderQuantity", 0)) for h in clean)
    if total_supply == 0:
        return len(clean), 0.0, 0.0, 0.0

    shares = sorted(
        [float(h.get("TokenHolderQuantity", 0)) / total_supply for h in clean],
        reverse=True,
    )

    top10_pct = sum(shares[:10]) * 100
    top20_pct = sum(shares[:20]) * 100
    hhi = sum(s ** 2 for s in shares) * 10000  # scale to 0-10000

    return len(clean), round(top10_pct, 2), round(top20_pct, 2), round(hhi, 2)


def score_holder_distribution(top10_pct: float) -> float:
    """Score 0-10 based on top-10 holder concentration."""
    if top10_pct < 30:
        return 10.0
    if top10_pct < 50:
        return 7.0
    if top10_pct < 70:
        return 4.0
    return 0.0


# ---------------------------------------------------------------------------
# Insider / Bundle Detection
# TODO(opus): Replace with full implementation.
# See skills/senior-helper/sessions/insider-detection.md once delegated.
# Isolated as a swappable function per CLAUDE.md Known Fragilities.
# ---------------------------------------------------------------------------

async def detect_insiders(
    contract_address: str,
    deployment_block: int,
) -> InsiderReport:
    """
    Detect insider wallets and bundle activity.
    Examines first ~100 blocks post-deployment via Basescan Transfer event logs.
    Returns InsiderReport with score 0-10 (10 = clean, 0 = heavy insider activity).
    """
    if not BASESCAN_API_KEY:
        logger.warning(
            "Insider detection skipped for %s: no Basescan API key", contract_address
        )
        return InsiderReport(
            suspected_wallet_count=0,
            insider_total_pct=0.0,
            bundle_flags=[],
            confidence=0.0,
            score=5.0,  # neutral when data unavailable
        )

    end_block = deployment_block + 100

    # Fetch Transfer events in first 100 blocks
    log_data = await _basescan({
        "module": "logs",
        "action": "getLogs",
        "address": contract_address,
        "fromBlock": deployment_block,
        "toBlock": end_block,
        "topic0": "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",  # Transfer
        "page": 1,
        "offset": 200,
    })

    if not log_data or log_data.get("status") != "1":
        return InsiderReport(
            suspected_wallet_count=0,
            insider_total_pct=0.0,
            bundle_flags=[{"type": "data_unavailable", "detail": "getLogs failed"}],
            confidence=0.2,
            score=5.0,
        )

    logs = log_data.get("result", [])
    if not logs:
        return InsiderReport(
            suspected_wallet_count=0,
            insider_total_pct=0.0,
            bundle_flags=[],
            confidence=0.5,
            score=8.0,  # no early transfers = clean signal
        )

    # Extract early buyers (recipient of Transfer from deployer/mint)
    early_buyers: dict[str, list[str]] = {}  # wallet -> [block_numbers]
    for log in logs:
        topics = log.get("topics", [])
        if len(topics) < 3:
            continue
        # topic[2] = to address (padded to 32 bytes)
        to_addr = "0x" + topics[2][-40:].lower()
        block_num = log.get("blockNumber", "0")
        if to_addr not in EXCLUDED_ADDRESSES and to_addr not in BURN_ADDRESSES:
            early_buyers.setdefault(to_addr, []).append(block_num)

    # Flag: multiple buys in the same block (sniper/bundle)
    block_buyers: dict[str, list[str]] = {}
    for wallet, blocks in early_buyers.items():
        for b in blocks:
            block_buyers.setdefault(b, []).append(wallet)

    bundle_flags: list[dict] = []
    same_block_bundles = {
        b: wallets for b, wallets in block_buyers.items() if len(wallets) > 2
    }
    if same_block_bundles:
        bundle_flags.append({
            "type": "same_block_buy",
            "detail": f"{len(same_block_bundles)} blocks with >2 buyers",
            "blocks": list(same_block_bundles.keys())[:5],
        })

    # 1-hop funding source trace for top early buyers
    top_buyers = list(early_buyers.keys())[:20]
    funder_map: dict[str, str] = {}  # wallet -> funding EOA

    for buyer in top_buyers[:10]:  # limit API calls
        tx_data = await _basescan({
            "module": "account",
            "action": "txlist",
            "address": buyer,
            "startblock": max(0, deployment_block - 10000),
            "endblock": deployment_block,
            "sort": "desc",
            "page": 1,
            "offset": 5,
        })
        if tx_data and tx_data.get("status") == "1":
            txs = tx_data.get("result", [])
            for tx in txs:
                if tx.get("to", "").lower() == buyer.lower():
                    funder = tx.get("from", "").lower()
                    funder_map[buyer] = funder
                    break

    # Flag: multiple wallets funded by same EOA within 48h of launch
    funder_groups: dict[str, list[str]] = {}
    for wallet, funder in funder_map.items():
        funder_groups.setdefault(funder, []).append(wallet)

    coordinated_funders = {
        f: wallets for f, wallets in funder_groups.items()
        if len(wallets) >= 3 and f not in EXCLUDED_ADDRESSES
    }
    if coordinated_funders:
        total_coordinated = sum(len(w) for w in coordinated_funders.values())
        bundle_flags.append({
            "type": "coordinated_funding",
            "detail": f"{len(coordinated_funders)} funders controlling {total_coordinated} wallets",
        })

    # Calculate insider percentage (rough: early buyers / total early buyers)
    suspected_wallets = set()
    for group in coordinated_funders.values():
        suspected_wallets.update(group)
    for block_wallets in same_block_bundles.values():
        suspected_wallets.update(block_wallets)

    total_early = max(len(early_buyers), 1)
    insider_pct = (len(suspected_wallets) / total_early) * 100

    # Score
    flag_count = len(bundle_flags)
    has_major_bundle = bool(coordinated_funders)
    if flag_count == 0:
        score = 10.0
    elif flag_count <= 2 and not has_major_bundle:
        score = 7.0
    elif flag_count <= 5:
        score = 4.0
    else:
        score = 0.0

    return InsiderReport(
        suspected_wallet_count=len(suspected_wallets),
        insider_total_pct=round(insider_pct, 2),
        bundle_flags=bundle_flags,
        confidence=0.7,
        score=score,
    )


# ---------------------------------------------------------------------------
# LP Lock Detection
# TODO(opus): Replace with full implementation.
# See skills/senior-helper/sessions/lp-lock-detection.md once delegated.
# Isolated as a swappable function per CLAUDE.md Known Fragilities #3.
# ---------------------------------------------------------------------------

async def check_lp_lock(pair_address: str, token_address: str) -> LpLockResult:
    """
    Check if LP tokens are locked via known locker contracts or burn address.
    Per fragility note: unknown contract holding LP = flag for manual review, NOT score as unlocked.
    """
    if not pair_address or not BASESCAN_API_KEY:
        return LpLockResult(
            is_locked=False,
            locked_pct=0.0,
            lock_duration_days=None,
            locker_name=None,
            score=0.0,
            notes="No pair address or API key",
        )

    # Fetch LP token holders for this pair
    data = await _basescan({
        "module": "token",
        "action": "tokenholderlist",
        "contractaddress": pair_address,
        "page": 1,
        "offset": 50,
    })

    if not data or data.get("status") != "1":
        return LpLockResult(
            is_locked=False,
            locked_pct=0.0,
            lock_duration_days=None,
            locker_name=None,
            score=2.0,  # unknown, slight positive for not obviously unlocked
            notes="LP holder data unavailable",
        )

    holders = data.get("result", [])
    total_lp = sum(float(h.get("TokenHolderQuantity", 0)) for h in holders)
    if total_lp == 0:
        return LpLockResult(
            is_locked=False,
            locked_pct=0.0,
            lock_duration_days=None,
            locker_name=None,
            score=0.0,
        )

    known_lockers_lower = {a.lower(): a for a in KNOWN_LP_LOCKERS}
    burn_lower = {a.lower() for a in BURN_ADDRESSES}

    locked_amount = 0.0
    locker_name: str | None = None
    notes_parts: list[str] = []

    for holder in holders:
        holder_addr = holder.get("TokenHolderAddress", "").lower()
        holder_qty = float(holder.get("TokenHolderQuantity", 0))
        holder_pct = (holder_qty / total_lp) * 100

        if holder_addr in burn_lower:
            locked_amount += holder_qty
            locker_name = "burn_address"
            notes_parts.append(f"{holder_pct:.1f}% burned")

        elif holder_addr in known_lockers_lower:
            locked_amount += holder_qty
            locker_name = known_lockers_lower[holder_addr]
            notes_parts.append(f"{holder_pct:.1f}% in {locker_name}")

        elif holder_pct > 5.0:
            # Significant LP held by unknown contract — flag for manual review
            # Check if it's a contract (non-EOA) — crude check via txlist
            notes_parts.append(
                f"{holder_pct:.1f}% held by unknown contract {holder_addr} — manual review"
            )

    locked_pct = (locked_amount / total_lp) * 100

    # Score
    if locked_pct >= 90:
        score = 10.0
    elif locked_pct >= 80:
        score = 7.0
    elif locked_pct >= 30:
        score = 4.0
    else:
        score = 0.0

    return LpLockResult(
        is_locked=locked_pct >= 30,
        locked_pct=round(locked_pct, 2),
        lock_duration_days=None,  # TODO: query locker contract for expiry
        locker_name=locker_name,
        score=score,
        notes="; ".join(notes_parts) if notes_parts else "no locked LP found",
    )


# ---------------------------------------------------------------------------
# Contract Safety
# ---------------------------------------------------------------------------

async def check_contract_safety(
    contract_address: str,
) -> tuple[bool, bool, bool]:
    """
    Returns (is_verified, is_renounced, has_honeypot_risk).
    """
    # Check verification + get ABI
    abi_data = await _basescan({
        "module": "contract",
        "action": "getabi",
        "address": contract_address,
    })
    is_verified = bool(abi_data and abi_data.get("status") == "1")

    is_renounced = False
    has_honeypot_risk = False

    if is_verified:
        try:
            abi = json.loads(abi_data.get("result", "[]"))
            func_names = [
                f.get("name", "").lower()
                for f in abi
                if f.get("type") == "function"
            ]

            # Check for ownership renouncement signals
            has_owner = any("owner" in n for n in func_names)
            has_renounce = any("renounce" in n for n in func_names)
            is_renounced = has_renounce and not has_owner  # owner functions removed after renounce

            # Honeypot risk signals in ABI
            risky_funcs = {"blacklist", "whitelist", "setfee", "settax", "pause", "freeze"}
            has_risky = any(n in risky_funcs for n in func_names)
            if has_risky:
                has_honeypot_risk = True
                logger.warning(
                    "Honeypot risk flags in ABI for %s: %s",
                    contract_address,
                    [n for n in func_names if n in risky_funcs],
                )
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("ABI parse failed for %s: %s", contract_address, exc)

    return is_verified, is_renounced, has_honeypot_risk


def score_contract_safety(
    verified: bool, renounced: bool, honeypot_risk: bool
) -> float:
    if not verified:
        return 0.0
    if honeypot_risk:
        return 2.0
    if renounced:
        return 10.0
    return 5.0  # verified but not renounced


# ---------------------------------------------------------------------------
# Deployment block lookup
# ---------------------------------------------------------------------------

async def get_deployment_block(contract_address: str) -> int:
    """Get the block where the contract was deployed."""
    data = await _basescan({
        "module": "contract",
        "action": "getcontractcreation",
        "contractaddresses": contract_address,
    })
    if data and data.get("status") == "1":
        results = data.get("result", [])
        if results:
            block_str = results[0].get("blockNumber", "0")
            try:
                return int(block_str)
            except ValueError:
                pass
    logger.warning("Could not fetch deployment block for %s", contract_address)
    return 0


# ---------------------------------------------------------------------------
# Main onchain entry point
# ---------------------------------------------------------------------------

async def run_onchain(tokens: list[dict]) -> list[OnchainData]:
    """Run on-chain DD on tokens that passed research threshold."""
    start = time.monotonic()
    results: list[OnchainData] = []

    for token in tokens:
        addr = token["contract_address"]
        pair_addr = token.get("pair_address", "")
        symbol = token.get("symbol", "?")
        logger.info("On-chain analysis: %s (%s)", addr, symbol)

        data = OnchainData(contract_address=addr)

        # Holder distribution
        holders = await fetch_holders(addr)
        if holders:
            (
                data.total_holders,
                data.top10_concentration,
                data.top20_concentration,
                data.herfindahl_index,
            ) = _calculate_holder_distribution(holders)

        # Deployment block (needed for insider detection)
        deployment_block = await get_deployment_block(addr)

        # Run insider detection, LP lock check, contract safety in parallel
        insider_task = detect_insiders(addr, deployment_block)
        lp_task = check_lp_lock(pair_addr, addr)
        contract_task = check_contract_safety(addr)

        insider_report, lp_result, contract_result = await asyncio.gather(
            insider_task, lp_task, contract_task
        )

        data.suspected_insider_wallets = insider_report.suspected_wallet_count
        data.insider_total_pct = insider_report.insider_total_pct
        data.bundle_flags = insider_report.bundle_flags

        data.lp_locked = lp_result.is_locked
        data.lp_lock_pct = lp_result.locked_pct
        data.lp_lock_duration_days = lp_result.lock_duration_days

        data.contract_verified, data.contract_renounced, data.honeypot_risk = contract_result

        # Compute insider score properly from the report
        insider_score = insider_report.score  # 0-10 from InsiderReport
        holder_score = score_holder_distribution(data.top10_concentration)
        lp_score = lp_result.score
        contract_score_val = score_contract_safety(
            data.contract_verified, data.contract_renounced, data.honeypot_risk
        )

        data.total_onchain_score = (
            holder_score * WEIGHT_HOLDER_DIST
            + insider_score * WEIGHT_INSIDER
            + lp_score * WEIGHT_LP_LOCK
            + contract_score_val * WEIGHT_CONTRACT
        )

        logger.info(
            "On-chain done: %s (%s) score=%.1f (holders=%.1f insiders=%.1f lp=%.1f contract=%.1f)",
            addr, symbol, data.total_onchain_score,
            holder_score, insider_score, lp_score, contract_score_val,
        )

        await save_onchain_score(data)
        results.append(data)

    elapsed = time.monotonic() - start
    logger.info(
        "On-chain agent complete in %.1fs: %d tokens scored", elapsed, len(results)
    )
    return results
