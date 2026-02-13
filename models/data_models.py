from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class FlagReason(Enum):
    HIGH_COST_ZERO_CONVERSIONS = "high_cost_zero_conversions"
    LOW_CTR = "low_ctr"
    HIGH_CPC = "high_cpc"
    LOW_CONVERSION_RATE = "low_conversion_rate"
    AI_IRRELEVANT = "ai_irrelevant"
    AI_BORDERLINE = "ai_borderline"


class RelevanceVerdict(Enum):
    RELEVANT = "relevant"
    IRRELEVANT = "irrelevant"
    BORDERLINE = "borderline"


@dataclass
class SearchTermRow:
    """One row from the parsed Google Ads search terms CSV.
    CTR and conv_rate are stored as decimals (e.g. 0.05 = 5%)."""

    search_term: str
    match_type: str
    campaign: str
    ad_group: str
    clicks: int
    impressions: int
    ctr: float
    avg_cpc: float
    cost: float
    conversions: float
    conv_rate: float
    keyword: Optional[str] = None
    added_excluded: Optional[str] = None


@dataclass
class RuleThresholds:
    """User-configurable thresholds for rule-based analysis."""

    min_clicks: int = 5
    min_impressions: int = 10
    max_cost_zero_conv: float = 10.0
    min_ctr: float = 0.02  # 2%
    max_cpc: float = 5.0
    min_conv_rate: float = 0.01  # 1%
    min_clicks_for_ctr_rule: int = 10
    min_clicks_for_conv_rule: int = 20


@dataclass
class FlaggedTerm:
    """A search term flagged by one or more analysis methods."""

    search_term: str
    reasons: list[FlagReason] = field(default_factory=list)
    rule_details: list[str] = field(default_factory=list)
    ai_verdict: Optional[RelevanceVerdict] = None
    ai_explanation: Optional[str] = None
    clicks: int = 0
    impressions: int = 0
    cost: float = 0.0
    conversions: float = 0.0
    ctr: float = 0.0
    avg_cpc: float = 0.0
    conv_rate: float = 0.0
    campaign: str = ""
    ad_group: str = ""
    priority_score: float = 0.0


@dataclass
class AnalysisResult:
    """Complete output of the combined analysis pipeline."""

    total_terms_parsed: int
    terms_analyzed: int
    flagged_terms: list[FlaggedTerm]
    rule_only_count: int
    ai_only_count: int
    both_count: int
    skipped_low_volume: int
    business_description: str
    thresholds_used: RuleThresholds
