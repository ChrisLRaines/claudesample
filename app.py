import dataclasses
import json

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_session import Session

from config import Config
from models.data_models import (
    AnalysisResult,
    FlaggedTerm,
    FlagReason,
    RelevanceVerdict,
    RuleThresholds,
    SearchTermRow,
)
from services.csv_parser import CSVParser, CSVParserError
from services.analyzer_orchestrator import AnalyzerOrchestrator
from services.sheets_exporter import SheetsExporter, SheetsExporterError

app = Flask(__name__)
app.config.from_object(Config)
Session(app)


@app.route("/")
def index():
    """Upload page."""
    return render_template("upload.html")


@app.route("/upload", methods=["POST"])
def upload():
    """Handle CSV upload, parse, store in session, redirect to configure."""
    file = request.files.get("csv_file")
    if not file or not file.filename:
        flash("Please select a CSV file.", "error")
        return redirect(url_for("index"))

    if not file.filename.lower().endswith(".csv"):
        flash("Only CSV files are accepted.", "error")
        return redirect(url_for("index"))

    business_description = request.form.get("business_description", "").strip()
    if not business_description:
        flash("Please provide a business description for AI analysis.", "error")
        return redirect(url_for("index"))

    try:
        parser = CSVParser()
        content = file.read()
        rows = parser.parse(content, file.filename)
    except CSVParserError as e:
        flash(f"CSV parsing error: {str(e)}", "error")
        return redirect(url_for("index"))

    # Store parsed rows in server-side session
    session["parsed_rows"] = [dataclasses.asdict(r) for r in rows]
    session["business_description"] = business_description
    session["filename"] = file.filename

    flash(f"Successfully parsed {len(rows)} search terms.", "success")
    return redirect(url_for("configure"))


@app.route("/configure")
def configure():
    """Show threshold configuration form pre-filled with defaults."""
    if "parsed_rows" not in session:
        flash("Please upload a CSV file first.", "error")
        return redirect(url_for("index"))

    return render_template(
        "configure.html",
        term_count=len(session["parsed_rows"]),
        filename=session.get("filename", ""),
        defaults=Config,
    )


@app.route("/analyze", methods=["POST"])
def analyze():
    """Run combined analysis with user-configured thresholds."""
    if "parsed_rows" not in session:
        flash("Session expired. Please upload again.", "error")
        return redirect(url_for("index"))

    # Build thresholds from form (convert % inputs to decimals)
    thresholds = RuleThresholds(
        min_clicks=int(request.form.get("min_clicks", 5)),
        min_impressions=int(request.form.get("min_impressions", 10)),
        max_cost_zero_conv=float(request.form.get("max_cost_zero_conv", 10)),
        min_ctr=float(request.form.get("min_ctr", 2)) / 100.0,
        max_cpc=float(request.form.get("max_cpc", 5.0)),
        min_conv_rate=float(request.form.get("min_conv_rate", 1)) / 100.0,
        min_clicks_for_ctr_rule=int(
            request.form.get("min_clicks_for_ctr_rule", 10)
        ),
        min_clicks_for_conv_rule=int(
            request.form.get("min_clicks_for_conv_rule", 20)
        ),
    )

    use_ai = request.form.get("use_ai") == "on"

    # Reconstruct SearchTermRow objects from session
    rows = [SearchTermRow(**rd) for rd in session["parsed_rows"]]
    business_desc = session.get("business_description", "")

    try:
        orchestrator = AnalyzerOrchestrator(
            thresholds=thresholds,
            business_description=business_desc,
            use_ai=use_ai,
        )
        result = orchestrator.analyze(rows)
    except Exception as e:
        flash(f"Analysis error: {str(e)}", "error")
        return redirect(url_for("configure"))

    # Store serialized result for export
    session["analysis_result"] = _serialize_result(result)

    return render_template("results.html", result=result)


@app.route("/export", methods=["POST"])
def export():
    """Export analysis results to Google Sheets."""
    if "analysis_result" not in session:
        flash("No analysis results to export.", "error")
        return redirect(url_for("index"))

    result = _deserialize_result(session["analysis_result"])
    client_name = request.form.get("client_name", "")

    try:
        exporter = SheetsExporter()
        sheet_url = exporter.export(result, client_name)
    except SheetsExporterError as e:
        flash(f"Export error: {str(e)}", "error")
        return render_template("results.html", result=result)
    except Exception as e:
        flash(f"Unexpected export error: {str(e)}", "error")
        return render_template("results.html", result=result)

    flash("Exported to Google Sheets!", "success")
    return render_template("results.html", result=result, sheet_url=sheet_url)


@app.route("/results")
def results_page():
    """Re-render results from session (for back-navigation)."""
    if "analysis_result" not in session:
        return redirect(url_for("index"))
    result = _deserialize_result(session["analysis_result"])
    return render_template("results.html", result=result)


def _serialize_result(result: AnalysisResult) -> dict:
    """Convert AnalysisResult to a JSON-serializable dict for session storage."""

    def convert(obj):
        if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
            return dataclasses.asdict(obj)
        if hasattr(obj, "value"):  # Enum
            return obj.value
        raise TypeError(f"Object of type {type(obj)} is not serializable")

    return json.loads(json.dumps(dataclasses.asdict(result), default=convert))


def _deserialize_result(data: dict) -> AnalysisResult:
    """Reconstruct AnalysisResult from a session-stored dict."""
    thresholds = RuleThresholds(**data["thresholds_used"])

    flagged = []
    for ft_dict in data["flagged_terms"]:
        ft_dict["reasons"] = [FlagReason(r) for r in ft_dict["reasons"]]
        ft_dict["ai_verdict"] = (
            RelevanceVerdict(ft_dict["ai_verdict"])
            if ft_dict["ai_verdict"]
            else None
        )
        flagged.append(FlaggedTerm(**ft_dict))

    return AnalysisResult(
        total_terms_parsed=data["total_terms_parsed"],
        terms_analyzed=data["terms_analyzed"],
        flagged_terms=flagged,
        rule_only_count=data["rule_only_count"],
        ai_only_count=data["ai_only_count"],
        both_count=data["both_count"],
        skipped_low_volume=data["skipped_low_volume"],
        business_description=data["business_description"],
        thresholds_used=thresholds,
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
