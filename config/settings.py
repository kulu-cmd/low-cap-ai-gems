from dotenv import load_dotenv
import os

load_dotenv()

# --- API Keys ---
BASESCAN_API_KEY: str = os.getenv("BASESCAN_API_KEY", "")
ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
GITHUB_TOKEN: str = os.getenv("GITHUB_TOKEN", "")
BASE_RPC_URL: str = os.getenv("BASE_RPC_URL", "https://mainnet.base.org")

# --- API Base URLs ---
DEXSCREENER_BASE = "https://api.dexscreener.com"
GECKOTERMINAL_BASE = "https://api.geckoterminal.com/api/v2"
BASESCAN_BASE = "https://api.basescan.org/api"
GITHUB_BASE = "https://api.github.com"

# --- Screening Filters ---
FDV_MIN = 100_000
FDV_MAX = 1_000_000
MAX_TOKEN_AGE_DAYS = 180
MIN_LIQUIDITY_USD = 10_000
MIN_VOLUME_24H = 500

# --- Accumulation Detection ---
ACCUMULATION_PRICE_BAND = 0.30
ACCUMULATION_MAX_SPIKE = 1.00
ACCUMULATION_MAX_DRAWDOWN = 0.60

# --- Research Scoring Weights ---
WEIGHT_DOCS = 2.0
WEIGHT_SOCIAL = 2.5
WEIGHT_GITHUB = 3.0
WEIGHT_CATALYST = 2.5

# --- On-chain Scoring Weights ---
WEIGHT_HOLDER_DIST = 2.5
WEIGHT_INSIDER = 3.0
WEIGHT_LP_LOCK = 2.5
WEIGHT_CONTRACT = 2.0

# --- Composite ---
WEIGHT_RESEARCH = 0.45
WEIGHT_ONCHAIN = 0.55

# --- Thresholds ---
RESEARCH_THRESHOLD = 40
ALERT_THRESHOLD_HIGH = 75
ALERT_THRESHOLD_MEDIUM = 55
ONCHAIN_HARD_FLOOR = 30

# --- HTTP Client ---
HTTP_TIMEOUT = 30.0
MAX_RETRIES = 3

# --- Rate Limiting (requests per second) ---
DEXSCREENER_RATE_LIMIT = 5
GECKOTERMINAL_RATE_LIMIT = 5
BASESCAN_RATE_LIMIT = 5
CLAUDE_API_RATE_LIMIT = 2
GITHUB_RATE_LIMIT = 10

# --- Discovery ---
GECKOTERMINAL_DISCOVERY_PAGES = 10
DEXSCREENER_BATCH_SIZE = 30

AI_SEARCH_TERMS = [
    "ai agent", "artificial intelligence", "machine learning",
    "neural network", "llm base", "autonomous agent",
]

# --- Scheduling ---
SCAN_INTERVAL_HOURS = 6

# --- Database ---
DB_PATH = "data/gems.db"

# --- Known System Addresses (exclude from holder analysis) ---
EXCLUDED_ADDRESSES: list[str] = [
    "0x0000000000000000000000000000000000000000",
    "0x000000000000000000000000000000000000dead",
    "0x000000000000000000000000000000000000dEaD",
    # Uniswap v3 factory and common routers on Base
    "0x33128a8fc17869897dce68ed026d694621f6fdfd",  # Uniswap V3 Factory Base
    "0x2626664c2603336E57B271c5C0b26F421741e481",  # Uniswap V3 Router2 Base
    "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24",  # Uniswap V2 Router Base
]

# --- Known LP Locker Contracts (Base chain) ---
KNOWN_LP_LOCKERS: list[str] = [
    "0xe2fE52FbE2Dc5FE6f17C3A9eDEcF039C44Bef18",  # Team.Finance Base
    "0xE2fE52fBE2DC5Fe6F17C3A9eDecf039C44bef18",  # Team.Finance (checksum variant)
    "0xDba68f07d1b7Ca219f78ae8582C213d975c25cAf",  # UNCX on Base
    "0x231278eDd38B00B07fBd52120CEf685B9BaEBCC1",  # Unicrypt on Base
]

# --- Claude Model ---
CLAUDE_MODEL = "claude-sonnet-4-6"
