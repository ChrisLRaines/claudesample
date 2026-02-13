from datetime import datetime

from google.oauth2 import service_account
from googleapiclient.discovery import build

from config import Config
from models.data_models import AnalysisResult, FlagReason

SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets",
]


class SheetsExporterError(Exception):
    """Raised when Google Sheets export fails."""

    pass


class SheetsExporter:
    """Creates a formatted Google Sheet of analysis results in a Drive folder."""

    def __init__(self):
        if not Config.GOOGLE_DRIVE_FOLDER_ID:
            raise SheetsExporterError(
                "GOOGLE_DRIVE_FOLDER_ID is not set. "
                "Please configure it in your .env file."
            )

        try:
            creds = service_account.Credentials.from_service_account_file(
                Config.GOOGLE_SERVICE_ACCOUNT_FILE, scopes=SCOPES
            )
        except FileNotFoundError:
            raise SheetsExporterError(
                f"Service account file not found: "
                f"{Config.GOOGLE_SERVICE_ACCOUNT_FILE}. "
                f"Please place your Google service account JSON key file "
                f"in the project root."
            )

        self.drive = build("drive", "v3", credentials=creds)
        self.sheets = build("sheets", "v4", credentials=creds)
        self.folder_id = Config.GOOGLE_DRIVE_FOLDER_ID

    def export(self, result: AnalysisResult, client_name: str = "") -> str:
        """Create a formatted Google Sheet and return its URL."""
        title = self._build_title(client_name)
        spreadsheet_id = self._create_in_folder(title)

        self._write_summary_sheet(spreadsheet_id, result)
        self._write_flagged_terms_sheet(spreadsheet_id, result)
        self._write_negative_keywords_sheet(spreadsheet_id, result)
        self._apply_formatting(spreadsheet_id)

        return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"

    def _build_title(self, client_name: str) -> str:
        date = datetime.now().strftime("%Y-%m-%d")
        prefix = f"{client_name} - " if client_name else ""
        return f"{prefix}Search Query Analysis - {date}"

    def _create_in_folder(self, title: str) -> str:
        """Create a blank spreadsheet directly in the configured Drive folder."""
        file_metadata = {
            "name": title,
            "mimeType": "application/vnd.google-apps.spreadsheet",
            "parents": [self.folder_id],
        }
        try:
            f = (
                self.drive.files()
                .create(body=file_metadata, fields="id")
                .execute()
            )
        except Exception as e:
            raise SheetsExporterError(
                f"Failed to create spreadsheet in Drive folder "
                f"({self.folder_id}). Ensure the service account has "
                f"Editor access to the folder. Error: {str(e)}"
            )

        spreadsheet_id = f["id"]

        # Rename default Sheet1 and add additional sheets
        requests = [
            {
                "updateSheetProperties": {
                    "properties": {"sheetId": 0, "title": "Summary"},
                    "fields": "title",
                }
            },
            {
                "addSheet": {
                    "properties": {"title": "Flagged Terms", "sheetId": 1}
                }
            },
            {
                "addSheet": {
                    "properties": {"title": "Negative Keywords", "sheetId": 2}
                }
            },
        ]
        self.sheets.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": requests},
        ).execute()

        return spreadsheet_id

    def _write_summary_sheet(self, sid: str, result: AnalysisResult):
        """Write analysis summary statistics."""
        values = [
            ["Search Query Analysis Summary"],
            [],
            ["Metric", "Value"],
            ["Total Terms Parsed", result.total_terms_parsed],
            ["Terms Analyzed (above volume threshold)", result.terms_analyzed],
            ["Skipped (low volume)", result.skipped_low_volume],
            ["Total Flagged", len(result.flagged_terms)],
            ["Flagged by Rules Only", result.rule_only_count],
            ["Flagged by AI Only", result.ai_only_count],
            ["Flagged by Both", result.both_count],
            [],
            ["Business Description", result.business_description],
            [],
            ["Thresholds Used"],
            ["Min Clicks", result.thresholds_used.min_clicks],
            [
                "Max Cost (Zero Conv)",
                f"${result.thresholds_used.max_cost_zero_conv:.2f}",
            ],
            ["Min CTR", f"{result.thresholds_used.min_ctr:.1%}"],
            ["Max CPC", f"${result.thresholds_used.max_cpc:.2f}"],
            ["Min Conv Rate", f"{result.thresholds_used.min_conv_rate:.1%}"],
        ]
        self.sheets.spreadsheets().values().update(
            spreadsheetId=sid,
            range="Summary!A1",
            valueInputOption="USER_ENTERED",
            body={"values": values},
        ).execute()

    def _write_flagged_terms_sheet(self, sid: str, result: AnalysisResult):
        """Write full detail of every flagged term."""
        header = [
            "Priority",
            "Search Term",
            "Campaign",
            "Ad Group",
            "Clicks",
            "Impressions",
            "CTR",
            "Avg CPC",
            "Cost",
            "Conversions",
            "Conv Rate",
            "Rule Flags",
            "AI Verdict",
            "AI Explanation",
            "Rule Details",
        ]
        rows = [header]
        for i, ft in enumerate(result.flagged_terms, 1):
            rule_flags = ", ".join(
                r.value
                for r in ft.reasons
                if r not in (FlagReason.AI_IRRELEVANT, FlagReason.AI_BORDERLINE)
            )
            rows.append(
                [
                    i,
                    ft.search_term,
                    ft.campaign,
                    ft.ad_group,
                    ft.clicks,
                    ft.impressions,
                    f"{ft.ctr:.1%}",
                    f"${ft.avg_cpc:.2f}",
                    f"${ft.cost:.2f}",
                    ft.conversions,
                    f"{ft.conv_rate:.1%}",
                    rule_flags,
                    ft.ai_verdict.value if ft.ai_verdict else "",
                    ft.ai_explanation or "",
                    "; ".join(ft.rule_details),
                ]
            )

        self.sheets.spreadsheets().values().update(
            spreadsheetId=sid,
            range="'Flagged Terms'!A1",
            valueInputOption="USER_ENTERED",
            body={"values": rows},
        ).execute()

    def _write_negative_keywords_sheet(self, sid: str, result: AnalysisResult):
        """Write a clean list of recommended negative keywords.

        Only includes terms flagged as AI_IRRELEVANT or flagged by 2+ rules
        (strong candidates for negation).
        """
        header = [
            "Negative Keyword",
            "Match Type Suggestion",
            "Reason Summary",
            "Est. Cost Saved",
        ]
        rows = [header]

        for ft in result.flagged_terms:
            is_strong = (
                FlagReason.AI_IRRELEVANT in ft.reasons or len(ft.reasons) >= 2
            )
            if not is_strong:
                continue

            # Suggest match type: exact for short queries, phrase for longer
            words = ft.search_term.split()
            match_suggestion = "Exact" if len(words) <= 2 else "Phrase"

            reason_parts = []
            if FlagReason.AI_IRRELEVANT in ft.reasons:
                reason_parts.append("Semantically irrelevant")
            if FlagReason.HIGH_COST_ZERO_CONVERSIONS in ft.reasons:
                reason_parts.append("High cost, no conversions")
            if FlagReason.LOW_CTR in ft.reasons:
                reason_parts.append("Low CTR")
            if FlagReason.HIGH_CPC in ft.reasons:
                reason_parts.append("High CPC")
            if FlagReason.LOW_CONVERSION_RATE in ft.reasons:
                reason_parts.append("Low conversion rate")

            rows.append(
                [
                    ft.search_term,
                    match_suggestion,
                    "; ".join(reason_parts),
                    f"${ft.cost:.2f}",
                ]
            )

        self.sheets.spreadsheets().values().update(
            spreadsheetId=sid,
            range="'Negative Keywords'!A1",
            valueInputOption="USER_ENTERED",
            body={"values": rows},
        ).execute()

    def _apply_formatting(self, sid: str):
        """Apply formatting: bold headers, frozen rows, auto-resize columns."""
        requests = []

        for sheet_id in [0, 1, 2]:
            # Header row: bold + gray background
            header_row = 0 if sheet_id > 0 else 2  # Summary has title on row 0
            requests.append(
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": header_row,
                            "endRowIndex": header_row + 1,
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "textFormat": {"bold": True},
                                "backgroundColor": {
                                    "red": 0.9,
                                    "green": 0.9,
                                    "blue": 0.9,
                                },
                            }
                        },
                        "fields": "userEnteredFormat(textFormat,backgroundColor)",
                    }
                }
            )

            # Freeze header row
            freeze_row = 1 if sheet_id > 0 else 3
            requests.append(
                {
                    "updateSheetProperties": {
                        "properties": {
                            "sheetId": sheet_id,
                            "gridProperties": {"frozenRowCount": freeze_row},
                        },
                        "fields": "gridProperties.frozenRowCount",
                    }
                }
            )

            # Auto-resize columns
            requests.append(
                {
                    "autoResizeDimensions": {
                        "dimensions": {
                            "sheetId": sheet_id,
                            "dimension": "COLUMNS",
                            "startIndex": 0,
                            "endIndex": 15,
                        }
                    }
                }
            )

        # Bold the title row in Summary sheet
        requests.append(
            {
                "repeatCell": {
                    "range": {
                        "sheetId": 0,
                        "startRowIndex": 0,
                        "endRowIndex": 1,
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "textFormat": {"bold": True, "fontSize": 14},
                        }
                    },
                    "fields": "userEnteredFormat(textFormat)",
                }
            }
        )

        self.sheets.spreadsheets().batchUpdate(
            spreadsheetId=sid,
            body={"requests": requests},
        ).execute()
