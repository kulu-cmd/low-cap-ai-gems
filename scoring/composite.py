from config.settings import (
    ALERT_THRESHOLD_HIGH,
    ALERT_THRESHOLD_MEDIUM,
    ONCHAIN_HARD_FLOOR,
    WEIGHT_ONCHAIN,
    WEIGHT_RESEARCH,
)


def compute(research_score: float, onchain_score: float) -> float:
    """Composite score = research*0.45 + onchain*0.55."""
    return round(research_score * WEIGHT_RESEARCH + onchain_score * WEIGHT_ONCHAIN, 2)


def should_alert(composite_score: float, onchain_score: float) -> str | None:
    """
    Returns alert type string or None.
    Hard floor: onchain < 30 = no alert regardless.
    """
    if onchain_score < ONCHAIN_HARD_FLOOR:
        return None
    if composite_score >= ALERT_THRESHOLD_HIGH:
        return "HIGH_CONVICTION"
    if composite_score >= ALERT_THRESHOLD_MEDIUM:
        return "WORTH_A_LOOK"
    return None
