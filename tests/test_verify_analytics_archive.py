import importlib.util
import json
from pathlib import Path
from shutil import which
import struct
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest


def _biff_record(code, payload=b""):
    return struct.pack("<HH", code, len(payload)) + payload


def _write_card(path, visit_id, visit_date, services=(), *, patient="Пациент"):
    # BIFF2 is a compact XLS format understood by the same reader as the case archive.
    cells = {
        (0, 0): "№",
        (0, 1): visit_id,
        (1, 0): "Дата визита",
        (1, 1): visit_date,
        (3, 0): "Фамилия",
        (3, 1): "Синтетический",
        (4, 0): "Имя",
        (4, 1): patient,
    }
    for column, header in enumerate(("Наименование", "Врач", "Количество", "Цена", "Сумма")):
        cells[11, column] = header
    for row, service_row in enumerate(services, start=12):
        for column, value in enumerate(service_row):
            cells[row, column] = value
    records = [
        _biff_record(0x0009, struct.pack("<HH", 0x0002, 0x0010)),
        _biff_record(0x0042, struct.pack("<H", 1251)),
    ]
    for (row, column), value in sorted(cells.items()):
        coordinate = struct.pack("<HH3s", row, column, b"\0\0\0")
        if isinstance(value, str):
            data = value.encode("cp1251")
            records.append(_biff_record(0x0004, coordinate + bytes([len(data)]) + data))
        else:
            records.append(_biff_record(0x0003, coordinate + struct.pack("<d", value)))
    path.write_bytes(b"".join([*records, _biff_record(0x000A)]))


@unittest.skipUnless(importlib.util.find_spec("xlrd"), "requires xlrd for archive verification")
class VerifyAnalyticsArchiveTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def run_verifier(self, source, argument="--xls-dir"):
        return subprocess.run(
            [sys.executable, "-B", "-m", "scripts.verify_analytics_archive", argument, str(source)],
            capture_output=True,
            encoding="utf-8",
            cwd=Path(__file__).resolve().parents[1],
            check=False,
        )

    def test_xls_folder_reconciles_source_totals_and_keeps_detail_private(self):
        _write_card(
            self.directory / "Private patient label.xls",
            1,
            "01.01.2026",
            [("Private service label", "Private clinician label", 2, 100, 100.10)],
        )
        _write_card(self.directory / "second.xls", 2, "31.01.2026")

        result = self.run_verifier(self.directory)

        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["kpis"]["visit_count"], 2)
        self.assertEqual(summary["kpis"]["visits_with_services"], 1)
        self.assertEqual(summary["kpis"]["patient_count"], 1)
        self.assertEqual(summary["kpis"]["revenue"], "100.10")
        self.assertEqual(summary["kpis"]["historical_ltv"], "100.10")
        self.assertEqual(summary["quality"]["price_quantity_mismatches"], 1)
        self.assertEqual(summary["checks"]["monthly_rows"], 1)
        self.assertEqual(summary["checks"]["top_service_rows"], 1)
        self.assertNotIn("Private", result.stdout + result.stderr)

    def test_corrupt_workbook_returns_safe_diagnostic(self):
        (self.directory / "Private corrupt label.xls").write_bytes(b"not an Excel file")

        result = self.run_verifier(self.directory)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("XLS", result.stderr)
        self.assertNotIn("Private", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_duplicate_visit_number_returns_safe_diagnostic(self):
        _write_card(self.directory / "a.xls", 1, "01.01.2026")
        _write_card(self.directory / "b.xls", 1, "02.01.2026")

        result = self.run_verifier(self.directory)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("номер визита", result.stderr)

    def test_visit_number_outside_sqlite_integer_range_returns_safe_diagnostic(self):
        _write_card(self.directory / "Private patient label.xls", 2**63, "01.01.2026")

        result = self.run_verifier(self.directory)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("номер визита", result.stderr)
        self.assertNotIn("Private", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_inactive_revenue_comes_from_all_card_history(self):
        treatment = ("Синтетическая услуга", "Врач", 1, 100, 100.10)
        hygiene = ("Гигиена", "Врач", 1, 50, 50)
        consultation = ("Осмотр", "Врач", 1, 10, 10)
        _write_card(self.directory / "a.xls", 1, "01.01.2026", [treatment])
        _write_card(self.directory / "b.xls", 2, "02.01.2026")
        _write_card(self.directory / "c.xls", 3, "03.01.2026", [hygiene], patient="Разовый")
        _write_card(self.directory / "d.xls", 4, "31.12.2026", [consultation], patient="Недавний")

        result = self.run_verifier(self.directory)

        self.assertEqual(result.returncode, 0, result.stderr)
        audience = json.loads(result.stdout)["audience"]
        self.assertEqual(audience["inactive_regular"], 1)
        self.assertEqual(audience["inactive_one_time"], 1)
        self.assertEqual(audience["inactive_high_value"], 1)
        self.assertEqual(audience["inactive_historical_revenue"], "150.10")
        self.assertEqual(audience["inactive_high_value_historical_revenue"], "100.10")

    def test_identical_workbooks_are_reported_separately_from_duplicate_visit_numbers(self):
        workbook = self.directory / "a.xls"
        _write_card(workbook, 1, "01.01.2026")
        (self.directory / "b.xls").write_bytes(workbook.read_bytes())

        result = self.run_verifier(self.directory)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("содержимое XLS", result.stderr)

    @unittest.skipUnless(which("tar"), "requires tar for archive input")
    def test_archive_reconciles_nested_workbooks(self):
        workbook = self.directory / "Private archived label.xls"
        _write_card(workbook, 1, "31.01.2026")
        archive = self.directory / "cards.tar"
        with tarfile.open(archive, "w") as bundle:
            bundle.add(workbook, arcname="archive/private.xls")

        result = self.run_verifier(archive, "--archive")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["kpis"]["visit_count"], 1)
        self.assertNotIn("Private", result.stdout + result.stderr)

    @unittest.skipUnless(which("tar"), "requires tar for archive input")
    def test_archive_rejects_links_and_parent_directory_paths(self):
        for name, member_type in (("normal.xls", tarfile.SYMTYPE), ("../private.xls", tarfile.REGTYPE)):
            with self.subTest(member_type=member_type):
                archive = self.directory / "unsafe.tar"
                with tarfile.open(archive, "w") as bundle:
                    member = tarfile.TarInfo(name)
                    member.type = member_type
                    member.linkname = "ignored" if member_type == tarfile.SYMTYPE else ""
                    bundle.addfile(member)

                result = self.run_verifier(archive, "--archive")

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Недопустимые", result.stderr)
                self.assertNotIn("private.xls", result.stderr)
