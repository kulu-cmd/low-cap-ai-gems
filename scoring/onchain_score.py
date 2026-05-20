from agents.onchain import score_contract_safety, score_holder_distribution
from config.settings import WEIGHT_CONTRACT, WEIGHT_HOLDER_DIST, WEIGHT_INSIDER, WEIGHT_LP_LOCK
from utils.models import InsiderReport, LpLockResult, OnchainData


def compute(
    data: OnchainData,
    insider_score: float,
    lp_score: float,
) -> float:
    """Weighted composite on-chain score 0-100."""
    holder_score = score_holder_distribution(data.top10_concentration)
    contract_score = score_contract_safety(
        data.contract_verified, data.contract_renounced, data.honeypot_risk
    )
    return (
        holder_score * WEIGHT_HOLDER_DIST
        + insider_score * WEIGHT_INSIDER
        + lp_score * WEIGHT_LP_LOCK
        + contract_score * WEIGHT_CONTRACT
    )
