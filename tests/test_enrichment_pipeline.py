import json
import secrets
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

pytest.importorskip("google.genai", minversion="3.11.1")
pytest.importorskip("phonenumbers")
from enrichment_fakes import FakeProvider, policy, record
from test_campaign_pipeline import campaign  # noqa: F401
from test_offline_v2 import manifest, sheets

from prospect_cleaner.cli import main
from prospect_cleaner.enrichment import config, gemini_client
from prospect_cleaner.schemas import LEADS_COLUMNS


@pytest.fixture
def app(campaign, monkeypatch, capsys):
    output = campaign.output_path
    output.parent.mkdir(mode=0o700)
    fake = FakeProvider()
    key = secrets.token_hex(20)
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda: "S")
    actual = gemini_client.GeminiClient
    monkeypatch.setattr(gemini_client, "GeminiClient", lambda *args: fake)

    def configure(*rows, **kwargs):
        managed = policy(
            *rows,
            output_directory=str(output.parent),
            credential_sha256=sha256(key.encode()).hexdigest(),
            **kwargs,
        )
        monkeypatch.setattr(config, "_managed_bytes", lambda: managed.model_dump_json().encode())

    configure(record(phone="+15145550189"))

    def run(*args, section=None, limit=3):
        path = manifest(campaign, section if section is not None else {"enabled": True}, limit)
        assert main(["--campaign", str(path), *map(str, args)]) == 0
        log = capsys.readouterr()
        assert key not in log.err + log.out + output.with_suffix(".report.json").read_text(
            encoding="utf-8"
        )
        return SimpleNamespace(
            sheets=sheets(output),
            summary=json.loads(log.out).get("enrichment"),
            stderr=log.err,
            report=json.loads(output.with_suffix(".report.json").read_text(encoding="utf-8")),
        )

    return SimpleNamespace(
        actual=actual,
        run=run,
        configure=configure,
        client=fake,
        campaign=campaign,
        path=campaign.sources["accounts"].path,
        output=output,
        key=key,
    )


def approve(result, action="APPROVE"):
    path = Path(result.summary["review_path"])
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "@" not in str(data)
    for decision in data["decisions"]:
        decision["action"] = action
    path.write_text(json.dumps(data))
    return path


@pytest.mark.parametrize("answer", ["", "no", "N", "yes", " ", "non-tty", "cancel"])
def test_consent(app, answer, monkeypatch):
    original = app.run("--offline")

    def reply():
        if answer == "cancel":
            raise KeyboardInterrupt
        return answer

    monkeypatch.setattr("builtins.input", reply)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: answer != "non-tty")
    run = app.run("--online")
    assert run.sheets == original.sheets and not app.client.calls
    assert "Cuentas elegibles: 2" in run.stderr and "costes" in run.stderr
    assert run.summary is None


def test_disabled_no_policy_no_key(app, monkeypatch):
    assert app.run("--online", section={}).summary["reason"] == "DISABLED"
    assert (
        app.run("--online", section={"enabled": True, "require_confirmation": False}).summary[
            "status"
        ]
        == "SKIPPED"
    )
    monkeypatch.delenv("GEMINI_API_KEY")
    assert app.run().summary["reason"] == "MISSING_CREDENTIALS"
    monkeypatch.setattr(
        config, "_managed_bytes", lambda: (_ for _ in ()).throw(FileNotFoundError())
    )
    assert app.run("--online").summary["reason"] == "CHECK_IT_POLICY_MODEL_OR_OUTPUT"
    assert not app.client.calls


def test_review_and_replay(app):
    raw = app.path.read_bytes()
    original = app.run("--offline")
    pending = app.run()
    assert pending.summary["proposals"] == {"PENDING": 1}
    assert pending.summary["reported_tokens"] == 12
    assert pending.sheets["LEADS_READY"] == original.sheets["LEADS_READY"]
    assert pending.sheets["LEADS"] == original.sheets["LEADS"]
    assert "Auditoria_Enriquecimiento" in pending.sheets
    assert len(app.client.calls) == 1
    assert app.client.calls[0][0].target.company_name == "No Contacts Company"
    assert "Open Company" not in str(app.client.calls)
    rejected = app.run("--decisions", approve(pending, "REJECT"))
    assert rejected.sheets["LEADS_READY"] == original.sheets["LEADS_READY"]
    path = approve(pending)
    run = app.run("--offline", "--decisions", path)
    assert run.summary["proposals"] == {"APPROVED": 1}
    assert run.sheets["LEADS_READY"][0] == LEADS_COLUMNS
    assert [r[2] for r in run.sheets["LEADS_READY"][1:]] == ["john@example.com", "alex@example.org"]
    assert app.run("--decisions", path).sheets["LEADS_READY"] == run.sheets["LEADS_READY"]
    assert len(app.client.calls) == 1
    assert app.path.read_bytes() == raw


def test_changed_source_or_tampered_decision(app):
    path = approve(app.run())
    app.configure(record(work_email="changed@example.org"))
    result = app.run("--decisions", path)
    assert result.summary["obsolete_decisions"] == 1
    assert len(result.sheets["LEADS_READY"]) == 2
    data = json.loads(path.read_text())
    data["decisions"][0]["email"] = "fake@example.org"
    path.write_text(json.dumps(data))
    assert app.run("--decisions", path).summary["status"] == "SKIPPED"
    assert len(app.client.calls) == 1


def test_completion_preserves_original(app):
    wb = load_workbook(app.path)
    wb["Contacts"]["D2"] = None
    wb.save(app.path)
    wb.close()
    app.configure(
        record(
            company_name="ACME Inc.",
            contact_name="John Smith",
            domain="example.net",
            work_email=None,
            phone="+15145550187",
        )
    )
    pending = app.run()
    assert app.client.calls[0][0].requested_fields == ["phone"]
    assert pending.sheets["LEADS_READY"][1][6] is None
    result = app.run("--decisions", approve(pending))
    row = result.sheets["LEADS_READY"][1]
    assert row[2] == "john@example.com" and row[6] == "(514) 555-0187"


def test_new_active_lead_in_extra_sheet(app):
    path = approve(app.run())
    wb = load_workbook(app.path)
    sheet = wb.create_sheet("Extra")
    sheet.append(next(wb["active leads"].values))
    sheet.append(["100789", "Alex", "Example", "alex@example.org", "No Contacts Company"])
    wb.save(app.path)
    wb.close()
    sources = app.campaign.sources
    sources["active_leads"] = replace(sources["active_leads"], additional_sheets=("Extra",))
    result = app.run("--decisions", path)
    assert result.summary["proposals"] == {"BLOCKED": 1}
    assert "ACTIVE_LEAD" in result.sheets["Propuestas_Enriquecimiento"][1]
    assert len(result.sheets["LEADS_READY"]) == 2


def test_duplicate_global(app):
    app.configure(
        record(work_email="john@example.com", phone=None),
        corporate_domains={"No Contacts Company": ["example.org", "example.com"]},
    )
    result = app.run("--decisions", approve(app.run()))
    assert "DUPLICATE_EMAIL" in result.sheets["Propuestas_Enriquecimiento"][1]
    assert len(result.sheets["LEADS_READY"]) == 2


def test_limit_three_and_formula_safety(app):
    rows = [
        record(
            source_id=f"s{i}",
            contact_name=f"Test Person{i}",
            work_email=f"test{i}@example.org",
            job_title="=2+2",
            phone=None,
        )
        for i in range(4)
    ]
    app.configure(*rows)
    pending = app.run()
    assert pending.summary["proposals"] == {"PENDING": 3}
    wb = load_workbook(app.output)
    assert any(
        cell.value == "=2+2" and cell.data_type == "s"
        for row in wb["Propuestas_Enriquecimiento"]
        for cell in row
    )
    wb.close()
    result = app.run("--decisions", approve(pending))
    assert len([r for r in result.sheets["LEADS_READY"] if r[3] == "100789"]) == 3


def test_recheck_scoring(app):
    path = approve(app.run())
    app.path.with_name("rules.json").write_text(
        json.dumps(
            {
                "rules": [],
                "minimum_score": 60,
                "allow_fallback": True,
                "excluded_terms": ["director"],
            }
        )
    )
    result = app.run("--decisions", path)
    assert result.summary["proposals"] == {"BLOCKED": 1}
    assert "EXCLUDED" in result.sheets["Propuestas_Enriquecimiento"][1]


def test_failure_preserves_local(app):
    original = app.run("--offline")
    app.client.events.append(RuntimeError(app.key))
    run = app.run()
    assert run.summary["statuses"] == {"FAILED": 1}
    assert run.sheets["LEADS_READY"] == original.sheets["LEADS_READY"]
    assert app.key not in str(run.sheets)


def test_lock(app, monkeypatch, capsys):
    import os

    path = manifest(app.campaign, {"enabled": True})
    app.run("--offline")
    old = app.output.read_bytes()
    real = os.replace

    def locked(src, dst):
        if Path(dst) == app.output:
            raise PermissionError("locked")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", locked)
    assert main(["--campaign", str(path)]) == 1
    assert "locked" in capsys.readouterr().err
    assert app.output.read_bytes() == old and not list(app.output.parent.glob("*.review-*.json"))


def test_conflicting_identity_preserves_existing_email(app):
    wb = load_workbook(app.path)
    wb["Contacts"]["D2"] = None
    wb.save(app.path)
    wb.close()
    app.configure(
        record(
            company_name="ACME Inc.",
            contact_name="John Smith",
            domain="example.net",
            work_email="other@example.net",
            phone="+15145550187",
        )
    )
    result = app.run("--decisions", approve(app.run()))
    assert result.summary["proposals"] == {"BLOCKED": 1}
    assert result.sheets["LEADS_READY"][1][6] is None
    assert any(
        "other@example.net" in row and "john@example.com" in row
        for row in result.sheets["Propuestas_Enriquecimiento"]
    )


def test_ambiguous_source_not_approvable(app):
    app.configure(record(), record(source_id="r2", work_email="alex2@example.org"))
    result = app.run()
    assert "review_path" not in result.summary
    assert result.summary["statuses"] == {"AMBIGUOUS": 1}
    assert len(result.sheets["LEADS_READY"]) == 2


def test_approval_cannot_bypass_new_open_opp(app):
    path = approve(app.run())
    wb = load_workbook(app.path)
    wb["Open Opps"].append(["No Contacts Company", "New opportunity", "Open"])
    wb.save(app.path)
    wb.close()
    result = app.run("--decisions", path)
    assert result.report["accounts"]["excluded"] == 2
    assert not any(r[3] == "100789" for r in result.sheets["LEADS_READY"])
    assert len(app.client.calls) == 1


def test_policy_revoked_during_confirmation(app, monkeypatch):
    def confirm():
        app.configure(record(), limits={"max_attempts": 1})
        return "S"

    monkeypatch.setattr("builtins.input", confirm)
    result = app.run()
    assert result.summary["reason"] == "IT_POLICY_CHANGED"
    assert not app.client.calls


def test_directory_permissions(app):
    import os

    if os.name != "posix":
        pytest.skip("Los permisos POSIX no se aplican en Windows")
    app.output.parent.chmod(0o755)
    assert app.run().summary["reason"] == "CHECK_IT_POLICY_MODEL_OR_OUTPUT"
    assert not app.client.calls


def test_expired_review(app):
    path = approve(app.run())
    data = json.loads(path.read_text())
    data["created_at"] = "2001-01-01T00:00:00+00:00"
    path.write_text(json.dumps(data))
    result = app.run("--decisions", path)
    assert result.summary["status"] == "SKIPPED"
    assert len(result.sheets["LEADS_READY"]) == 2
    assert len(app.client.calls) == 1


def test_no_data_without_evidence(app):
    app.configure(record(access="INACCESSIBLE"))
    result = app.run()
    assert result.summary["attempts"] == 0 and result.summary["statuses"] == {"BLOCKED": 1}
    assert "INACCESSIBLE" in result.sheets["Auditoria_Enriquecimiento"][1]
    assert not app.client.calls


def test_cli_through_sdk_with_simulated_transport(app, monkeypatch):
    import httpx2

    calls = []

    async def send(self, request, **kwargs):
        calls.append(request)
        result = json.dumps(
            {
                "outcome": "MATCH",
                "findings": [
                    {
                        "source_id": "source-1",
                        "company_name": "No Contacts Company",
                        "contact_name": "Alex Example",
                        "job_title": "Director",
                        "channels": ["email", "phone"],
                    }
                ],
            }
        )
        return httpx2.Response(
            200,
            request=request,
            json={
                "id": "r",
                "status": "completed",
                "usage": {"total_tokens": 51},
                "steps": [{"type": "model_output", "content": [{"type": "text", "text": result}]}],
            },
        )

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    monkeypatch.setattr(gemini_client, "GeminiClient", app.actual)
    pending = app.run("--online")
    (req,) = calls
    assert pending.summary["reported_tokens"] == 51
    for secret in [
        app.key,
        "alex@example.org",
        "514555",
        "100789",
        "100123",
        "001ABC",
        "Open Company",
        "Alice",
        "John",
    ]:
        assert secret not in req.content.decode()
    assert pending.report["leads"]["ready"] == 1
    approved = app.run("--decisions", approve(pending))
    assert len(calls) == 1 and approved.report["leads"]["ready"] == 2


def test_ambiguous_account_numbers_prevent_discovery(app):
    wb = load_workbook(app.path)
    wb["Accounts"].append(["Sales Rep D", "100790", "No Contacts Company", "H4A 1A1"])
    wb.save(app.path)
    wb.close()
    result = app.run()
    assert not app.client.calls and result.summary["reason"] == "NO_TARGETS"


def test_wrong_project_key_blocked_before_provider(app, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", secrets.token_hex(32))
    result = app.run("--online")
    assert result.summary["reason"] == "CHECK_CREDENTIALS" and not app.client.calls


def test_changed_job_is_visible_for_review(app):
    wb = load_workbook(app.path)
    wb["Contacts"]["D2"] = None
    wb.save(app.path)
    wb.close()
    app.configure(
        record(
            company_name="ACME Inc.",
            contact_name="John Smith",
            domain="example.net",
            work_email=None,
            phone="+15145550187",
            job_title="Manager",
        )
    )
    result = app.run()
    assert "review_path" not in result.summary
    assert any(
        "Manager" in row and "Director" in row and "CONFLICTING" in row
        for row in result.sheets["Propuestas_Enriquecimiento"]
    )
