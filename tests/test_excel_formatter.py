import pandas as pd
import pytest

from openpyxl import load_workbook, Workbook

from prospect_cleaner.schemas import LEADS_COLUMNS
from prospect_cleaner.lead_generation import (
    LeadGenerationResult,
)
from prospect_cleaner.excel_formatter import (
    write_lead_workbook,
)


def make_generation(statuses):

    rows = []
    audits = []

    for index, status in enumerate(statuses):

        lead = {
            column: ""
            for column in LEADS_COLUMNS
        }

        lead.update({
            "FirstName": "John",
            "LastName": "Smith",
            "Email": f"john{index}@example.com",
            "Account number": "100123",
            "Account Name": "ACME Inc.",
            "Title": "Director",
            "Phone": "(514) 555-0123",
            "Country": "Canada",
            "City": "Québec",
            "Zip/Postal Code": "H2X 1Y4",
            "Lead source desc": "Sales Rep",
        })

        if status == "NEEDS_ENRICHMENT":

            for field in (
                "FirstName",
                "LastName",
                "Email",
                "Phone",
                "Title",
            ):
                lead[field] = ""

        rows.append(lead)

        audits.append({
            "excel_row": index + 2,
            "export_status": status,
        })

    return LeadGenerationResult(
        leads=pd.DataFrame(
            rows,
            columns=LEADS_COLUMNS,
        ),
        audit=pd.DataFrame(
            audits,
            columns=[
                "excel_row",
                "export_status",
            ],
        ),
    )


def test_create_workbook(tmp_path):

    output = tmp_path / "LEADS.xlsx"

    result = write_lead_workbook(
        output,
        make_generation(["READY"]),
    )

    assert result == output
    assert output.exists()

    workbook = load_workbook(output)

    assert workbook.sheetnames == [
        "LEADS",
        "LEADS_READY",
        "Auditoria_LEADS",
    ]

    workbook.close()


def test_exact_leads_columns(tmp_path):

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        make_generation(["READY"]),
    )

    workbook = load_workbook(output)

    headers = [
        cell.value
        for cell in workbook["LEADS"][1]
    ]

    assert headers == list(LEADS_COLUMNS)

    workbook.close()


def test_active_lead_yellow(tmp_path):

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        make_generation([
            "REVIEW_ACTIVE_LEAD",
        ]),
    )

    workbook = load_workbook(output)

    for cell in workbook["LEADS"][2]:

        assert cell.fill.fgColor.rgb.endswith(
            "FFFF00"
        )

    workbook.close()


def test_output_review_yellow(tmp_path):

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        make_generation([
            "REVIEW_OUTPUT_DATA",
        ]),
    )

    workbook = load_workbook(output)

    assert (
        workbook["LEADS"]["A2"]
        .fill.fgColor.rgb.endswith("FFFF00")
    )

    workbook.close()


def test_enrichment_gray(tmp_path):

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        make_generation([
            "READY",
            "NEEDS_ENRICHMENT",
        ]),
    )

    workbook = load_workbook(output)

    assert (
        workbook["LEADS"]["A3"]
        .fill.fgColor.rgb.endswith("E7E6E6")
    )

    assert workbook["LEADS"]["D3"].value == (
        "100123"
    )

    workbook.close()


def test_ready_sheet_only_approved(tmp_path):

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        make_generation([
            "READY",
            "REVIEW_ACTIVE_LEAD",
            "REVIEW_OUTPUT_DATA",
            "NEEDS_ENRICHMENT",
        ]),
    )

    workbook = load_workbook(output)

    assert workbook["LEADS"].max_row == 5
    assert workbook["LEADS_READY"].max_row == 2

    workbook.close()


def test_preserve_text_values(tmp_path):

    generation = make_generation(["READY"])

    generation.leads.loc[
        0, "Zip/Postal Code"
    ] = "00123"

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        generation,
    )

    workbook = load_workbook(output)
    sheet = workbook["LEADS"]

    assert sheet["D2"].value == "100123"
    assert sheet["D2"].data_type == "s"

    assert sheet["J2"].value == "00123"
    assert sheet["J2"].number_format == "@"

    assert sheet["G2"].value == (
        "(514) 555-0123"
    )

    workbook.close()


def test_formula_injection_prevention(tmp_path):

    generation = make_generation(["READY"])

    generation.leads.loc[
        0, "Description"
    ] = "=1+1"

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        generation,
    )

    workbook = load_workbook(output)

    cell = workbook["LEADS"]["O2"]

    assert cell.value == "=1+1"
    assert cell.data_type == "s"

    workbook.close()


def test_extra_audit_sheets(tmp_path):

    extra_sheets = {
        "Revision": pd.DataFrame({
            "candidates": [
                ("100123", "100456")
            ],
            "reason": [
                pd.NA
            ],
        }),
    }

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        make_generation(["READY"]),
        extra_sheets=extra_sheets,
    )

    workbook = load_workbook(output)

    assert "Revision" in workbook.sheetnames

    assert workbook["Revision"]["A2"].value == (
        '["100123", "100456"]'
    )

    assert workbook["Revision"]["B2"].value is None

    workbook.close()


def test_empty_workbook(tmp_path):

    output = write_lead_workbook(
        tmp_path / "LEADS.xlsx",
        make_generation([]),
    )

    workbook = load_workbook(output)

    assert workbook["LEADS"].max_row == 1
    assert workbook["LEADS_READY"].max_row == 1

    workbook.close()


def test_invalid_audit_row(tmp_path):

    generation = make_generation(["READY"])

    generation.audit.loc[
        0, "excel_row"
    ] = 100

    with pytest.raises(
        ValueError,
        match="filas de auditoría",
    ):
        write_lead_workbook(
            tmp_path / "LEADS.xlsx",
            generation,
        )


def test_atomic_export_failure(
    tmp_path,
    monkeypatch,
):

    output = tmp_path / "LEADS.xlsx"

    output.write_bytes(b"previous content")

    def fail_save(self, filename):
        raise OSError("Simulated save failure")

    monkeypatch.setattr(
        Workbook,
        "save",
        fail_save,
    )

    with pytest.raises(OSError):

        write_lead_workbook(
            output,
            make_generation(["READY"]),
        )

    assert output.read_bytes() == (
        b"previous content"
    )

    assert len(list(tmp_path.iterdir())) == 1