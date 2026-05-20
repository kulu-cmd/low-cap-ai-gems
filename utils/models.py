from dataclasses import dataclass, field


@dataclass
class TokenData:
    contract_address: str
    symbol: str
    name: str
    chain: str = "base"
    pair_address: str | None = None
    dex: str | None = None
    fdv: float | None = None
    market_cap: float | None = None
    liquidity_usd: float | None = None
    volume_24h: float | None = None
    price_usd: float | None = None
    pair_created_at: int | None = None  # unix timestamp
    price_change_5m: float | None = None
    price_change_1h: float | None = None
    price_change_6h: float | None = None
    price_change_24h: float | None = None
    website_url: str | None = None
    twitter_handle: str | None = None
    telegram_url: str | None = None
    category: str | None = None
    category_confidence: float = 0.0
    in_accumulation: bool = False
    accumulation_confidence: float = 0.0


@dataclass
class InsiderReport:
    suspected_wallet_count: int
    insider_total_pct: float
    bundle_flags: list[dict]
    confidence: float
    score: float  # 0-10


@dataclass
class LpLockResult:
    is_locked: bool
    locked_pct: float
    lock_duration_days: int | None
    locker_name: str | None
    score: float  # 0-10
    notes: str = ""


@dataclass
class ResearchData:
    contract_address: str
    website_exists: bool = False
    docs_exists: bool = False
    docs_quality_score: float = 0.0
    twitter_exists: bool = False
    twitter_followers: int = 0
    twitter_activity_score: float = 0.0
    telegram_exists: bool = False
    telegram_members: int = 0
    github_exists: bool = False
    github_repos: int = 0
    github_commits_30d: int = 0
    github_contributors: int = 0
    github_score: float = 0.0
    catalyst_notes: list[dict] = field(default_factory=list)
    catalyst_score: float = 0.0
    claude_summary: str = ""
    total_research_score: float = 0.0


@dataclass
class OnchainData:
    contract_address: str
    total_holders: int = 0
    top10_concentration: float = 0.0
    top20_concentration: float = 0.0
    herfindahl_index: float = 0.0
    deployer_address: str | None = None
    deployer_still_holding: bool = False
    deployer_pct: float = 0.0
    suspected_insider_wallets: int = 0
    insider_total_pct: float = 0.0
    bundle_flags: list[dict] = field(default_factory=list)
    lp_locked: bool = False
    lp_lock_duration_days: int | None = None
    lp_lock_pct: float = 0.0
    contract_verified: bool = False
    contract_renounced: bool = False
    honeypot_risk: bool = False
    total_onchain_score: float = 0.0
