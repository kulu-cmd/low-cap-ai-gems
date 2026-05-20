from config.settings import WEIGHT_CATALYST, WEIGHT_DOCS, WEIGHT_GITHUB, WEIGHT_SOCIAL
from utils.models import ResearchData


def compute(data: ResearchData) -> float:
    """Weighted composite research score 0-100."""
    return (
        data.docs_quality_score * WEIGHT_DOCS
        + data.twitter_activity_score * WEIGHT_SOCIAL
        + data.github_score * WEIGHT_GITHUB
        + data.catalyst_score * WEIGHT_CATALYST
    )
