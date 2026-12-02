"""Run log and live Excel writer: behaviour a QA run depends on."""
import datetime
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "qa-run" / "scripts"))
import excel_live  # noqa: E402
import run_log  # noqa: E402

T0 = datetime.datetime(2026, 1, 5, 9, 0, 0)


def at(sec):
    return T0 + datetime.timedelta(seconds=sec)


def sample_run(path):
    run_log.append(path, "start", now=at(0), ticket="ITEM-101", title="Totals match")
    run_log.append(path, "stage-start", now=at(1), stage="Read ticket")
    run_log.append(path, "stage-end", now=at(20), stage="Read ticket")
    run_log.append(path, "approved", now=at(60))
    run_log.append(path, "stage-start", now=at(61), stage="Run checks")
    run_log.append(path, "check", now=at(81), id="1", title="Region total", kind="screen", result="pass")
    run_log.append(path, "check", now=at(90), id="2", title="Row count", kind="database", result="fail")
    run_log.append(path, "stage-end", now=at(95), stage="Run checks")
    run_log.append(path, "end", now=at(100))


def test_run_log_times_each_stage_and_check(tmp_path):
    log = tmp_path / "run.jsonl"
    sample_run(log)
    rows = run_log.read(log)
    checks = [r for r in rows if r["event"] == "check"]
    assert [c["seconds"] for c in checks] == [20.0, 9.0]   # since stage start, then since the previous check
    s = run_log.summary(rows)
    assert s["stages"] == [("Read ticket", 19.0), ("Run checks", 34.0)]
    assert (s["checks"], s["passed"], s["failed"], s["total_seconds"]) == (2, 1, 1, 100.0)


@pytest.mark.parametrize("bad", [
    lambda p: run_log.append(p, "check", now=at(5), id="1", title="x", kind="screen", result="pass"),
    lambda p: run_log.append(p, "stage-end", now=at(5), stage="Never started"),
])
def test_run_log_refuses_moments_without_a_start(tmp_path, bad):
    log = tmp_path / "run.jsonl"
    with pytest.raises(SystemExit):
        bad(log)


def test_run_log_refuses_bad_kind_result_and_unfinished_end(tmp_path):
    log = tmp_path / "run.jsonl"
    run_log.append(log, "start", now=at(0), ticket="I", title="t")
    with pytest.raises(SystemExit):
        run_log.append(log, "check", now=at(1), id="1", title="x", kind="visual", result="pass")
    with pytest.raises(SystemExit):
        run_log.append(log, "check", now=at(1), id="1", title="x", kind="screen", result="ok")
    run_log.append(log, "stage-start", now=at(2), stage="Run checks")
    with pytest.raises(SystemExit):
        run_log.append(log, "end", now=at(3))


def test_run_log_refuses_a_second_run_in_one_file(tmp_path):
    log = tmp_path / "run.jsonl"
    sample_run(log)
    with pytest.raises(SystemExit):
        run_log.append(log, "stage-start", now=at(200), stage="Rerun")
    with pytest.raises(SystemExit):
        run_log.append(log, "start", now=at(200), ticket="I", title="t")


# ---------- Excel ----------

SETTINGS = {"excel_sheet": "Results", "excel_first_row": 3,
            "excel_columns": {"id": "A", "title": "B", "result": "C", "seconds": "D", "kind": "AA"}}


class FakeCell:
    def __init__(self, store, key):
        self.store, self.key = store, key

    @property
    def Value(self):
        return self.store.get(self.key)

    @Value.setter
    def Value(self, v):
        self.store[self.key] = v

    def Select(self):
        self.store["_selected"] = self.key


class FakeSheet:
    def __init__(self):
        self.cells = {}
        self.saves = 0

    def Cells(self, r, c):
        return FakeCell(self.cells, (r, c))

    def Activate(self):
        pass


class FakeBook:
    def __init__(self, name, sheet):
        self.FullName, self.sheet, self.saved = name, sheet, 0

    def Worksheets(self, name):
        assert name == "Results"
        return self.sheet

    def Save(self):
        self.saved += 1


class FakeBooks:
    def __init__(self, books):
        self.books = books

    @property
    def Count(self):
        return len(self.books)

    def __call__(self, i):
        return self.books[i - 1]

    def Open(self, name):
        b = FakeBook(name, FakeSheet())
        self.books.append(b)
        return b


class FakeExcel:
    def __init__(self, books=()):
        self.Workbooks = FakeBooks(list(books))
        self.Visible = False
        self.ScreenUpdating = False


def test_live_excel_writes_into_the_already_open_workbook_and_shows_each_row(tmp_path):
    run_file = tmp_path / "run.xlsx"
    sheet = FakeSheet()
    sheet.cells[(3, 1)] = "1"   # row 3 already holds check 1
    sheet.cells[(4, 1)] = "   "   # a cell holding only spaces counts as empty
    book = FakeBook(str(run_file.resolve()), sheet)
    excel = FakeExcel([book])
    s, live = excel_live.open_sheet(run_file.resolve(), "Results", excel=excel)
    assert live and excel.Visible and excel.ScreenUpdating
    row = excel_live.write_row(s, SETTINGS, {"id": "2", "title": "Row count", "result": "pass",
                                             "seconds": 9.0, "kind": "database"})
    assert row == 4
    assert sheet.cells[(4, 1)] == "2" and sheet.cells[(4, 3)] == "pass" and sheet.cells[(4, 27)] == "database"
    assert sheet.cells["_selected"] == (4, 1)      # the view moves to the new row
    assert book.saved == 1 and excel.Workbooks.Count == 1   # no second copy opened


def test_falls_back_to_the_file_when_excel_is_not_there_and_says_so(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    template = tmp_path / "template.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "Results"
    wb.save(template)
    s = dict(SETTINGS, excel_template=str(template))
    run_file = excel_live.start_run_file(s, tmp_path / "runs" / "run1.xlsx")

    class NoExcel:
        def __getattr__(self, name):
            raise OSError("Excel not installed")

        def __setattr__(self, name, value):
            raise OSError("Excel not installed")

    sheet, live = excel_live.open_sheet(run_file, "Results", excel=NoExcel())
    assert not live
    assert "will not redraw live" in capsys.readouterr().err
    excel_live.write_row(sheet, s, {"id": "1", "title": "Region total", "result": "pass"})
    excel_live.write_row(sheet, s, {"id": "2", "title": "Row count", "result": "fail"})
    ws = openpyxl.load_workbook(run_file)["Results"]
    assert [ws["A3"].value, ws["A4"].value, ws["C4"].value] == ["1", "2", "fail"]
    assert openpyxl.load_workbook(template)["Results"]["A3"].value is None   # the template is never written


def test_a_past_run_file_is_never_overwritten(tmp_path):
    template = tmp_path / "t.xlsx"
    template.write_bytes(b"x")
    s = dict(SETTINGS, excel_template=str(template))
    (tmp_path / "run.xlsx").write_bytes(b"old")
    with pytest.raises(SystemExit):
        excel_live.start_run_file(s, tmp_path / "run.xlsx")
    assert (tmp_path / "run.xlsx").read_bytes() == b"old"


def test_settings_missing_or_wrong_are_refused(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"excel_sheet": "R"}))
    with pytest.raises(SystemExit):
        excel_live.load_settings(p)
    p.write_text(json.dumps(dict(SETTINGS, excel_template="t", excel_columns={"title": "B"})))
    with pytest.raises(SystemExit):
        excel_live.load_settings(p)
    p.write_text(json.dumps(dict(SETTINGS, excel_template="t", excel_columns={"id": "A", "colour": "B"})))
    with pytest.raises(SystemExit):
        excel_live.load_settings(p)


def test_column_letters():
    assert [excel_live.col_index(x) for x in ("A", "Z", "AA", "ab")] == [1, 26, 27, 28]


# ---------- database: read only ----------
import db_query  # noqa: E402


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM sales WHERE region = 'North'",
    "with t as (select region, sum(amount) a from sales group by region) select * from t;",
    "SELECT last_update, created_at FROM orders -- delete later\n",
    "SELECT * FROM notes WHERE text = 'please delete this row'",
    "SELECT 1 /* drop this check later */",
])
def test_plain_reads_pass(sql):
    assert db_query.check_read_only(sql)


@pytest.mark.parametrize("sql", [
    "DELETE FROM sales",
    "UPDATE sales SET amount = 0",
    "SELECT * INTO backup_sales FROM sales",
    "SELECT 1; DROP TABLE sales",
    "/* SELECT */ TRUNCATE TABLE sales",
    "WITH x AS (SELECT 1 a) DELETE FROM sales",
    "EXEC sp_who",
    "SELECT 1; SELECT 2",
    "",
])
def test_anything_that_could_write_is_refused(sql):
    with pytest.raises(SystemExit):
        db_query.check_read_only(sql)


def test_command_needs_a_query_slot_and_puts_the_query_there():
    with pytest.raises(SystemExit):
        db_query.build_command({"db_command": ["sqlcmd", "-Q"]}, "SELECT 1")
    assert db_query.build_command({"db_command": ["sqlcmd", "-E", "-Q", "{query}"]}, "SELECT 1") == \
        ["sqlcmd", "-E", "-Q", "SELECT 1"]
