import io
import re

import pandas as pd

from models.data_models import SearchTermRow

# Maps canonical column names to known aliases across Google Ads export formats
COLUMN_ALIASES = {
    "search_term": [
        "Search term",
        "Search Term",
        "Query",
        "search_term",
        "Search query",
        "search term",
    ],
    "match_type": [
        "Match type",
        "Search term match type",
        "match_type",
        "Match Type",
    ],
    "campaign": ["Campaign", "campaign", "Campaign name"],
    "ad_group": ["Ad group", "Ad Group", "ad_group", "Ad group name"],
    "clicks": ["Clicks", "clicks"],
    "impressions": ["Impressions", "Impr.", "Impr", "impressions"],
    "ctr": ["CTR", "ctr", "Click-through rate"],
    "avg_cpc": ["Avg. CPC", "Avg CPC", "avg_cpc", "Average CPC"],
    "cost": ["Cost", "cost", "Spend"],
    "conversions": ["Conversions", "conversions", "Conv.", "Conv"],
    "conv_rate": [
        "Conv. rate",
        "Conversion rate",
        "conv_rate",
        "Conv. Rate",
        "Conv rate",
    ],
    "keyword": ["Keyword", "keyword"],
    "added_excluded": ["Added/Excluded", "added_excluded"],
}

REQUIRED_COLUMNS = {"search_term", "clicks", "impressions", "cost"}


class CSVParserError(Exception):
    """Raised when the CSV cannot be parsed into a valid search terms report."""

    pass


class CSVParser:
    def parse(self, file_content: bytes, filename: str) -> list[SearchTermRow]:
        """Parse a Google Ads search terms report CSV into SearchTermRow objects."""
        text = self._decode(file_content)
        text = self._strip_metadata_rows(text)
        df = self._read_dataframe(text)
        df = self._normalize_columns(df)
        df = self._strip_summary_rows(df)
        df = self._convert_types(df)
        self._validate(df)
        return self._to_rows(df)

    def _decode(self, content: bytes) -> str:
        """Try multiple encodings (Google Ads sometimes uses UTF-8-BOM)."""
        for encoding in ["utf-8-sig", "utf-8", "latin-1"]:
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise CSVParserError("Unable to decode file. Unsupported encoding.")

    def _strip_metadata_rows(self, text: str) -> str:
        """Remove Google Ads UI metadata preamble (account name, date range).

        Strategy: scan the first 5 lines for one that looks like a header row
        (contains at least 3 known column-like tokens). Discard everything before it.
        """
        lines = text.strip().split("\n")
        for i, line in enumerate(lines[:5]):
            lower = line.lower()
            matches = sum(
                1
                for kw in [
                    "search term",
                    "campaign",
                    "clicks",
                    "impressions",
                    "cost",
                    "ctr",
                ]
                if kw in lower
            )
            if matches >= 3:
                return "\n".join(lines[i:])
        # Fallback: assume first line is the header
        return text

    def _read_dataframe(self, text: str) -> pd.DataFrame:
        """Read CSV text into a DataFrame."""
        try:
            return pd.read_csv(io.StringIO(text), dtype=str)
        except Exception as e:
            raise CSVParserError(f"Failed to read CSV: {str(e)}")

    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Map export column names to canonical names via the alias map."""
        # Strip whitespace from column names
        df.columns = df.columns.str.strip()

        rename_map = {}
        for canonical, aliases in COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in df.columns:
                    rename_map[alias] = canonical
                    break

        df = df.rename(columns=rename_map)

        missing = REQUIRED_COLUMNS - set(df.columns)
        if missing:
            raise CSVParserError(
                f"Missing required columns: {missing}. "
                f"Found columns: {list(df.columns)}"
            )
        return df

    def _strip_summary_rows(self, df: pd.DataFrame) -> pd.DataFrame:
        """Remove Total/summary rows and 'Other search terms' aggregate row."""
        if "search_term" not in df.columns:
            return df

        st = df["search_term"].astype(str).str.strip().str.lower()
        mask = st.str.startswith("total") | st.str.contains("other search terms")
        return df[~mask].reset_index(drop=True)

    def _convert_types(self, df: pd.DataFrame) -> pd.DataFrame:
        """Parse numeric fields, handling $, %, commas, and '--' placeholders."""

        def parse_numeric(series: pd.Series) -> pd.Series:
            return (
                series.astype(str)
                .str.replace(r"[,$%]", "", regex=True)
                .str.replace("--", "0")
                .str.strip()
                .apply(pd.to_numeric, errors="coerce")
                .fillna(0)
            )

        for col in ["clicks", "impressions", "cost", "conversions", "avg_cpc"]:
            if col in df.columns:
                df[col] = parse_numeric(df[col])

        # CTR and conv_rate: might be "5.2%" (parsed to 5.2) or 0.052 (already decimal)
        for col in ["ctr", "conv_rate"]:
            if col in df.columns:
                raw = parse_numeric(df[col])
                # If max > 1, values were percentages — convert to decimals
                if raw.max() > 1:
                    raw = raw / 100.0
                df[col] = raw

        df["clicks"] = df["clicks"].astype(int)
        df["impressions"] = df["impressions"].astype(int)
        return df

    def _validate(self, df: pd.DataFrame) -> None:
        """Ensure we have at least one data row."""
        if len(df) == 0:
            raise CSVParserError("No data rows found after parsing.")

    def _to_rows(self, df: pd.DataFrame) -> list[SearchTermRow]:
        """Convert DataFrame to list of SearchTermRow dataclass instances."""
        rows = []
        for _, r in df.iterrows():
            rows.append(
                SearchTermRow(
                    search_term=str(r.get("search_term", "")).strip(),
                    match_type=str(r.get("match_type", "")).strip(),
                    campaign=str(r.get("campaign", "")).strip(),
                    ad_group=str(r.get("ad_group", "")).strip(),
                    clicks=int(r.get("clicks", 0)),
                    impressions=int(r.get("impressions", 0)),
                    ctr=float(r.get("ctr", 0)),
                    avg_cpc=float(r.get("avg_cpc", 0)),
                    cost=float(r.get("cost", 0)),
                    conversions=float(r.get("conversions", 0)),
                    conv_rate=float(r.get("conv_rate", 0)),
                    keyword=r.get("keyword") if "keyword" in df.columns else None,
                    added_excluded=(
                        r.get("added_excluded")
                        if "added_excluded" in df.columns
                        else None
                    ),
                )
            )
        return rows
