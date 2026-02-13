import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Optional

import anthropic

from config import Config
from models.data_models import RelevanceVerdict, SearchTermRow

SYSTEM_PROMPT = """You are an expert Google Ads analyst. Your job is to evaluate whether search terms are semantically relevant to a specific business.

For each search term, you must decide:
- RELEVANT: The query clearly relates to the business and could represent a potential customer.
- IRRELEVANT: The query is clearly unrelated, targets a different service/product, or indicates wrong intent (e.g., DIY when the business sells professional services, job seekers, competitors by name, completely different industry).
- BORDERLINE: The query is tangentially related but unlikely to convert well.

Respond ONLY with the XML format shown. Do not include any other text."""


def build_batch_prompt(business_description: str, terms: list[str]) -> str:
    """Build the user prompt for a batch of search terms."""
    numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(terms))
    return f"""<business_description>
{business_description}
</business_description>

<search_terms>
{numbered}
</search_terms>

For each numbered search term above, evaluate its relevance to the business described. Respond in this exact XML format:

<results>
<term id="1" verdict="RELEVANT|IRRELEVANT|BORDERLINE">brief explanation</term>
<term id="2" verdict="RELEVANT|IRRELEVANT|BORDERLINE">brief explanation</term>
...
</results>"""


@dataclass
class AITermResult:
    """AI analysis result for a single search term."""

    verdict: RelevanceVerdict
    explanation: str


class AIAnalyzerError(Exception):
    """Raised when the AI analyzer encounters an unrecoverable error."""

    pass


def parse_ai_response(response_text: str, expected_count: int) -> list[AITermResult]:
    """Parse the XML response from Claude. Tolerant of minor formatting issues."""
    match = re.search(r"<results>(.*?)</results>", response_text, re.DOTALL)
    if not match:
        raise AIAnalyzerError("No <results> block found in AI response")

    results_xml = f"<results>{match.group(1)}</results>"

    try:
        root = ET.fromstring(results_xml)
    except ET.ParseError:
        raise AIAnalyzerError("Failed to parse AI response XML")

    verdict_map = {
        "RELEVANT": RelevanceVerdict.RELEVANT,
        "IRRELEVANT": RelevanceVerdict.IRRELEVANT,
        "BORDERLINE": RelevanceVerdict.BORDERLINE,
    }

    parsed = []
    for term_elem in root.findall("term"):
        verdict_str = term_elem.get("verdict", "BORDERLINE").upper()
        explanation = (term_elem.text or "").strip()
        verdict = verdict_map.get(verdict_str, RelevanceVerdict.BORDERLINE)
        parsed.append(AITermResult(verdict=verdict, explanation=explanation))

    # Pad with BORDERLINE if the AI returned fewer results than expected
    while len(parsed) < expected_count:
        parsed.append(
            AITermResult(
                verdict=RelevanceVerdict.BORDERLINE,
                explanation="AI did not return a result for this term",
            )
        )

    return parsed[:expected_count]


class AIAnalyzer:
    """Analyzes search terms for semantic relevance using Claude API."""

    def __init__(self):
        if not Config.ANTHROPIC_API_KEY:
            raise AIAnalyzerError(
                "ANTHROPIC_API_KEY is not set. "
                "Please configure it in your .env file."
            )
        self.client = anthropic.Anthropic(api_key=Config.ANTHROPIC_API_KEY)
        self.model = Config.CLAUDE_MODEL
        self.batch_size = Config.AI_BATCH_SIZE
        self.max_tokens = Config.AI_MAX_TOKENS

    def analyze(
        self,
        terms: list[SearchTermRow],
        business_description: str,
        min_clicks: int = 1,
        min_impressions: int = 1,
    ) -> dict[str, AITermResult]:
        """Analyze all terms for semantic relevance.

        Returns dict keyed by search_term string. Deduplicates terms
        before sending to reduce API calls.
        """
        # Filter to terms worth analyzing
        worth_analyzing = [
            t
            for t in terms
            if t.clicks >= min_clicks or t.impressions >= min_impressions
        ]

        # Deduplicate (same query can appear in multiple campaign/ad_group combos)
        unique_terms = list(dict.fromkeys(t.search_term for t in worth_analyzing))

        results: dict[str, AITermResult] = {}

        for i in range(0, len(unique_terms), self.batch_size):
            batch = unique_terms[i : i + self.batch_size]
            batch_results = self._analyze_batch(batch, business_description)
            for term_str, result in zip(batch, batch_results):
                results[term_str] = result

        return results

    def _analyze_batch(
        self, terms: list[str], business_description: str
    ) -> list[AITermResult]:
        """Send one batch to Claude and parse the response."""
        user_prompt = build_batch_prompt(business_description, terms)

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )
            response_text = response.content[0].text
            return parse_ai_response(response_text, len(terms))
        except (anthropic.APIError, AIAnalyzerError) as e:
            # On failure, return BORDERLINE for all terms so the pipeline continues
            return [
                AITermResult(
                    verdict=RelevanceVerdict.BORDERLINE,
                    explanation=f"AI analysis failed: {str(e)}",
                )
                for _ in terms
            ]
