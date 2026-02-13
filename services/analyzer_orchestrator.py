import math

from models.data_models import (
    AnalysisResult,
    FlaggedTerm,
    FlagReason,
    RelevanceVerdict,
    RuleThresholds,
    SearchTermRow,
)
from services.ai_analyzer import AIAnalyzer, AIAnalyzerError, AITermResult
from services.rule_engine import RuleEngine


class AnalyzerOrchestrator:
    """Combines rule-based and AI analysis, computes priority scores."""

    def __init__(
        self,
        thresholds: RuleThresholds,
        business_description: str,
        use_ai: bool = True,
    ):
        self.rule_engine = RuleEngine(thresholds)
        self.ai_analyzer = None
        if use_ai and business_description:
            try:
                self.ai_analyzer = AIAnalyzer()
            except AIAnalyzerError:
                # AI unavailable — proceed with rules only
                pass
        self.business_description = business_description
        self.thresholds = thresholds

    def analyze(self, terms: list[SearchTermRow]) -> AnalysisResult:
        """Run the combined analysis pipeline."""
        # Step 1: Rule-based analysis on all terms
        rule_results = self.rule_engine.evaluate_all(terms)

        # Step 2: AI analysis (if enabled and available)
        ai_results: dict[str, AITermResult] = {}
        if self.ai_analyzer and self.business_description:
            ai_results = self.ai_analyzer.analyze(
                terms,
                self.business_description,
                min_clicks=self.thresholds.min_clicks,
                min_impressions=self.thresholds.min_impressions,
            )

        # Step 3: Merge results and compute priority scores
        flagged: list[FlaggedTerm] = []
        rule_only = ai_only = both = skipped = 0

        for term in terms:
            # Volume filter
            if (
                term.clicks < self.thresholds.min_clicks
                and term.impressions < self.thresholds.min_impressions
            ):
                skipped += 1
                continue

            rule_res = rule_results.get(term.search_term)
            ai_res = ai_results.get(term.search_term)

            has_rule_flag = rule_res is not None and rule_res.flagged
            has_ai_flag = ai_res is not None and ai_res.verdict in (
                RelevanceVerdict.IRRELEVANT,
                RelevanceVerdict.BORDERLINE,
            )

            if not has_rule_flag and not has_ai_flag:
                continue

            ft = FlaggedTerm(
                search_term=term.search_term,
                clicks=term.clicks,
                impressions=term.impressions,
                cost=term.cost,
                conversions=term.conversions,
                ctr=term.ctr,
                avg_cpc=term.avg_cpc,
                conv_rate=term.conv_rate,
                campaign=term.campaign,
                ad_group=term.ad_group,
            )

            if has_rule_flag:
                ft.reasons.extend(rule_res.reasons)
                ft.rule_details.extend(rule_res.details)

            if ai_res:
                ft.ai_verdict = ai_res.verdict
                ft.ai_explanation = ai_res.explanation
                if ai_res.verdict == RelevanceVerdict.IRRELEVANT:
                    ft.reasons.append(FlagReason.AI_IRRELEVANT)
                elif ai_res.verdict == RelevanceVerdict.BORDERLINE:
                    ft.reasons.append(FlagReason.AI_BORDERLINE)

            ft.priority_score = self._compute_priority(ft, term)

            if has_rule_flag and has_ai_flag:
                both += 1
            elif has_rule_flag:
                rule_only += 1
            else:
                ai_only += 1

            flagged.append(ft)

        # Sort by priority (highest = most urgent to negate)
        flagged.sort(key=lambda f: f.priority_score, reverse=True)

        return AnalysisResult(
            total_terms_parsed=len(terms),
            terms_analyzed=len(terms) - skipped,
            flagged_terms=flagged,
            rule_only_count=rule_only,
            ai_only_count=ai_only,
            both_count=both,
            skipped_low_volume=skipped,
            business_description=self.business_description,
            thresholds_used=self.thresholds,
        )

    def _compute_priority(self, ft: FlaggedTerm, term: SearchTermRow) -> float:
        """Compute a priority score for ranking flagged terms.

        Higher score = more urgent to add as a negative keyword.
        """
        score = 0.0

        # Cost component (log scale to avoid extreme outliers dominating)
        score += math.log1p(term.cost) * 2.0

        # AI verdict component
        if ft.ai_verdict == RelevanceVerdict.IRRELEVANT:
            score += 10.0
        elif ft.ai_verdict == RelevanceVerdict.BORDERLINE:
            score += 4.0

        # Rule flag count (excluding AI flags)
        rule_flag_count = sum(
            1
            for r in ft.reasons
            if r not in (FlagReason.AI_IRRELEVANT, FlagReason.AI_BORDERLINE)
        )
        score += rule_flag_count * 3.0

        # Zero-conversion bonus
        if FlagReason.HIGH_COST_ZERO_CONVERSIONS in ft.reasons:
            score += 5.0

        return round(score, 2)
