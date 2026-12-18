import pytest
from openpyxl import Workbook

from prospect_cleaner.io_utils import read_table


@pytest.fixture
def excel_file(tmp_path):
    path = tmp_path / "accounts.xlsx"

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Accounts"

    sheet.append(["Account Number", "Account Name"])
    sheet.append(["000123", "Company A"])
    sheet.append(["100456", "Company B"])

    workbook.save(path)

    return path


def test_read_excel(excel_file):
    frame = read_table(excel_file, "Accounts")

    assert len(frame) == 2
    assert frame.iloc[0]["Account Name"] == "Company A"


def test_preserve_identifier(excel_file):
    frame = read_table(excel_file, "Accounts")

    assert frame.iloc[0]["Account Number"] == "000123"


def test_source_metadata(excel_file):
    frame = read_table(excel_file, "Accounts")

    assert frame.iloc[0]["_source_row"] == 2
    assert frame.iloc[0]["_source_sheet"] == "Accounts"
    assert frame.iloc[0]["_source_file"] == "accounts.xlsx"


def test_missing_sheet(excel_file):
    with pytest.raises(ValueError, match="no encontrada"):
        read_table(excel_file, "Unknown")


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_table(tmp_path / "missing.xlsx")


def test_duplicate_headers(tmp_path):
    path = tmp_path / "duplicate.xlsx"

    workbook = Workbook()
    sheet = workbook.active

    sheet.append(["Account Name", "Account Name"])
    sheet.append(["Company A", "Company B"])

    workbook.save(path)

    with pytest.raises(ValueError, match="duplicados"):
        read_table(path)


def test_csv_preserves_text(tmp_path):
    path = tmp_path / "accounts.csv"

    path.write_text(
        "Account Number,Account Name\n000123,NA\n",
        encoding="utf-8",
    )

    frame = read_table(path)

    assert frame.iloc[0]["Account Number"] == "000123"
    assert frame.iloc[0]["Account Name"] == "NA"


def test_empty_table_with_headers(tmp_path):
    path = tmp_path / "empty.xlsx"

    workbook = Workbook()
    workbook.active.append(["Account Name"])
    workbook.save(path)

    frame = read_table(path)

    assert frame.empty
    assert "Account Name" in frame.columns