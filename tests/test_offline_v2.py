import hashlib
import json
from pathlib import Path

from openpyxl import load_workbook
from test_campaign_pipeline import campaign, policy  # noqa: F401

from prospect_cleaner.cli import main
from prospect_cleaner.pipeline import process_campaign


def sheets(path):
    book = load_workbook(path)
    try:
        return {s.title: list(s.values) for s in book}
    finally:
        book.close()


def manifest(campaign, section=None, limit=3):
    path = campaign.output_path.parent.parent / "campaign.json"
    path.write_text(
        json.dumps(
            {
                "campaign_id": campaign.campaign_id,
                "output_path": str(campaign.output_path),
                "opportunities_are_open_only": True,
                "sources": {
                    k: {
                        "path": str(s.path),
                        "sheet": s.sheet,
                        "columns": s.columns,
                        "additional_sheets": list(s.additional_sheets),
                    }
                    for k, s in campaign.sources.items()
                },
            }
        ),
        encoding="utf-8",
    )
    rules = path.with_name("rules.json")
    if not rules.exists():
        rules.write_text(json.dumps({"rules": [], "minimum_score": 60, "allow_fallback": True}))
    settings = {"job_title_policy": rules.name, "max_contacts_per_account": limit}
    if section is not None:
        settings["online_enrichment"] = section
    path.with_suffix(".settings.json").write_text(json.dumps(settings))
    return path


def fingerprint(result):
    report = json.loads(result.report_path.read_text(encoding="utf-8"))
    for field in ("executed_at", "output_path"):
        del report[field]
    for source in report["sources"].values():
        source["path"] = Path(source["path"]).name
    return hashlib.sha256(
        json.dumps([sheets(result.output_path), report], sort_keys=True).encode()
    ).hexdigest()


def test_original_content(campaign, policy):
    result = process_campaign(campaign, policy)
    assert fingerprint(result) == "b0f6bff6ffb034646550dafc8b66061153fb7bd4fe3447aafa62114ab866701b"
    original = sheets(result.output_path)
    path = manifest(campaign, {"enabled": True})
    assert main(["--campaign", str(path), "--offline"]) == 0
    assert sheets(result.output_path) == original
    assert fingerprint(result) == "b0f6bff6ffb034646550dafc8b66061153fb7bd4fe3447aafa62114ab866701b"


def test_windows_launcher_routes():
    import re

    script = (Path(__file__).resolve().parents[1] / "intro.bat").read_bytes()
    assert b"\n" not in script.replace(b"\r\n", b"")
    text = script.decode().lower().replace("\r", "")
    labels = re.findall(r"^:([a-z0-9_]+)", text, re.MULTILINE)
    assert len(labels) == len(set(labels))
    assert set(re.findall(r"(?:goto|call) :([a-z0-9_]+)", text)) <= set(labels) | {"eof"}
    assert 'if "%setup_only%"=="1" goto :run_tests' in text
    assert "--offline --decisions" in text and "gemini_api_key" not in text
