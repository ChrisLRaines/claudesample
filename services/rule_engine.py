from dataclasses import dataclass, field

from models.data_models import FlagReason, RuleThresholds, SearchTermRow


@dataclass
class RuleResult:
    """Result of evaluating one search term against all rules."""

    flagged: bool
    reasons: list[FlagReason] = field(default_factory=list)
    details: list[str] = field(default_factory=list)


class RuleEngine:
    """Evaluates search terms against configurable performance thresholds.

    Rules:
        R1: High cost with zero conversions (wasting budget)
        R2: Low CTR (low relevance signal)
        R3: High CPC (overpriced traffic)
        R4: Low conversion rate (clicks that don't convert)
    """

    def __init__(self, thresholds: RuleThresholds):
        self.t = thresholds

    def evaluate(self, term: SearchTermRow) -> RuleResult:
        """Evaluate a single search term against all rules."""
        reasons = []
        details = []

        # Skip low-volume terms entirely
        if (
            term.clicks < self.t.min_clicks
            and term.impressions < self.t.min_impressions
        ):
            return RuleResult(flagged=False)

        # R1: High cost with zero conversions
        if (
            term.cost >= self.t.max_cost_zero_conv
            and term.conversions == 0
            and term.clicks >= self.t.min_clicks
        ):
            reasons.append(FlagReason.HIGH_COST_ZERO_CONVERSIONS)
            details.append(
                f"Spent ${term.cost:.2f} with 0 conversions "
                f"(threshold: ${self.t.max_cost_zero_conv:.2f})"
            )

        # R2: Low CTR (needs sufficient clicks to judge)
        if (
            term.ctr < self.t.min_ctr
            and term.clicks >= self.t.min_clicks_for_ctr_rule
        ):
            reasons.append(FlagReason.LOW_CTR)
            details.append(
                f"CTR {term.ctr:.1%} below threshold {self.t.min_ctr:.1%} "
                f"({term.clicks} clicks)"
            )

        # R3: High CPC
        if term.avg_cpc > self.t.max_cpc and term.clicks >= self.t.min_clicks:
            reasons.append(FlagReason.HIGH_CPC)
            details.append(
                f"Avg CPC ${term.avg_cpc:.2f} exceeds "
                f"${self.t.max_cpc:.2f} threshold"
            )

        # R4: Low conversion rate (needs sufficient clicks AND some conversions;
        # zero-conversion terms are already caught by R1)
        if (
            term.conv_rate < self.t.min_conv_rate
            and term.clicks >= self.t.min_clicks_for_conv_rule
            and term.conversions > 0
        ):
            reasons.append(FlagReason.LOW_CONVERSION_RATE)
            details.append(
                f"Conv rate {term.conv_rate:.1%} below "
                f"{self.t.min_conv_rate:.1%} ({term.clicks} clicks, "
                f"{term.conversions:.1f} conversions)"
            )

        return RuleResult(
            flagged=len(reasons) > 0,
            reasons=reasons,
            details=details,
        )

    def evaluate_all(self, terms: list[SearchTermRow]) -> dict[str, RuleResult]:
        """Evaluate all terms. Returns dict keyed by search_term string."""
        return {term.search_term: self.evaluate(term) for term in terms}
