AI_KEYWORDS: list[str] = [
    "ai", "artificial intelligence", "machine learning", "neural", "gpt",
    "llm", "agent", "autonomous", "inference", "cognitive", "deeplearn",
    "transformer", "diffusion", "generative", "copilot", "sentient",
    "agi", "compute", "gpu", "model", "training", "dataset",
]

MEME_KEYWORDS: list[str] = [
    "pepe", "doge", "shib", "inu", "moon", "elon", "wojak", "chad",
    "frog", "cat", "dog", "baby", "cum", "safe", "rocket", "lambo",
    "based", "gigachad", "npc", "mog", "goat",
]

PRIVACY_KEYWORDS: list[str] = [
    "privacy", "private", "anonymous", "zero knowledge", "zk", "mixer",
    "stealth", "confidential", "encrypted", "hidden", "secret",
]

DEFI_KEYWORDS: list[str] = [
    "swap", "yield", "farm", "liquidity", "vault", "lending", "borrow",
    "stake", "staking", "amm", "dex", "perpetual", "options", "derivative",
    "index", "rebase", "bond",
]

GAMING_KEYWORDS: list[str] = [
    "game", "gaming", "play", "nft", "metaverse", "quest", "arena",
    "battle", "rpg", "strategy", "sport", "fantasy",
]

SOCIAL_KEYWORDS: list[str] = [
    "social", "creator", "fan", "community", "dao", "governance",
    "reputation", "identity", "friend",
]

# Keywords that are ambiguous — require multi-signal confirmation for AI classification
AMBIGUOUS_AI_KEYWORDS: list[str] = [
    "agent", "model", "neural", "network", "compute", "gpu",
]

# Strong AI signals — single match is sufficient to flag as likely AI
STRONG_AI_KEYWORDS: list[str] = [
    "ai", "artificial intelligence", "machine learning", "llm", "gpt",
    "autonomous", "inference", "agi", "deeplearn", "transformer",
    "diffusion", "generative", "copilot", "sentient",
]


def keyword_classify(name: str, symbol: str, description: str = "") -> tuple[str, float]:
    """
    Classify token into a category using keyword matching.
    Returns (category, confidence) where confidence is 0.7 for keyword match.
    Ambiguous tokens return ('unknown', 0.0) — route to Claude.
    """
    text = f"{name} {symbol} {description}".lower()

    # Check for strong meme signals first — meme coins often borrow AI buzzwords
    meme_hits = sum(1 for kw in MEME_KEYWORDS if kw in text)
    if meme_hits >= 2:
        return "meme", 0.7

    # Strong AI signals
    strong_ai_hits = sum(1 for kw in STRONG_AI_KEYWORDS if kw in text)
    if strong_ai_hits >= 2:
        return "ai", 0.7
    if strong_ai_hits == 1 and meme_hits == 0:
        # Single strong AI keyword, no meme signals — likely AI but send to Claude if ambiguous
        ambiguous_hits = sum(1 for kw in AMBIGUOUS_AI_KEYWORDS if kw in text)
        if ambiguous_hits == 0:
            return "ai", 0.7

    # Privacy
    if any(kw in text for kw in PRIVACY_KEYWORDS):
        return "privacy", 0.7

    # DeFi
    defi_hits = sum(1 for kw in DEFI_KEYWORDS if kw in text)
    if defi_hits >= 2:
        return "defi", 0.7

    # Gaming
    if sum(1 for kw in GAMING_KEYWORDS if kw in text) >= 2:
        return "gaming", 0.7

    # Social
    if sum(1 for kw in SOCIAL_KEYWORDS if kw in text) >= 2:
        return "social", 0.7

    # Single meme hit
    if meme_hits == 1:
        return "meme", 0.7

    # Ambiguous — route to Claude
    return "unknown", 0.0
