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
        self.Name = pathlib.PureWindowsPath(name).name if "\\" in name else pathlib.PurePosixPath(name).name

    def Activate(self):
        pass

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

    def no_excel():
        raise ImportError("No module named win32com")

    sheet, live = excel_live.open_sheet(run_file, "Results", connect=no_excel)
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


def test_once_excel_is_there_its_errors_stop_the_run_instead_of_writing_the_file(tmp_path):
    class Broken(FakeExcel):
        @property
        def Workbooks(self):
            raise RuntimeError("file is locked")

        @Workbooks.setter
        def Workbooks(self, v):
            pass

    with pytest.raises(RuntimeError):
        excel_live.open_sheet(tmp_path / "run.xlsx", "Results", excel=Broken())


def test_open_workbook_found_by_name_when_excel_shows_a_web_path(tmp_path):
    sheet = FakeSheet()
    book = FakeBook("https://files.example.com/personal/QA runs/run.xlsx", sheet)
    excel = FakeExcel([book])
    s, live = excel_live.open_sheet(tmp_path / "run.xlsx", "Results", excel=excel)
    excel_live.write_row(s, SETTINGS, {"id": "1", "result": "pass"})
    assert excel.Workbooks.Count == 1 and sheet.cells[(3, 1)] == "1"


def test_busy_excel_is_retried_then_stops_with_a_plain_message(capsys):
    calls = []

    class Busy(Exception):
        hresult = 0x8001010A - 2**32

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise Busy()
        return "ok"

    assert excel_live.retry_busy(flaky, wait=5, sleep=lambda s: None) == "ok"
    assert "click out of the cell" in capsys.readouterr().err

    def always_busy():
        raise Busy()

    with pytest.raises(SystemExit) as e:
        excel_live.retry_busy(always_busy, wait=3, sleep=lambda s: None)
    assert "Nothing was written" in str(e.value)

    def other():
        raise ValueError("real error")

    with pytest.raises(ValueError):
        excel_live.retry_busy(other, sleep=lambda s: None)


def test_text_that_looks_like_a_formula_stays_text(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    sheet = FakeSheet()
    excel = FakeExcel([FakeBook(str((tmp_path / "run.xlsx").resolve()), sheet)])
    s, _ = excel_live.open_sheet((tmp_path / "run.xlsx").resolve(), "Results", excel=excel)
    excel_live.write_row(s, SETTINGS, {"id": "1", "title": "=244 seen", "result": "pass"})
    assert sheet.cells[(3, 2)] == "'=244 seen"
    wb = openpyxl.Workbook()
    wb.active.title = "Results"
    wb.save(tmp_path / "f.xlsx")
    fs = excel_live.FileSheet(tmp_path / "f.xlsx", "Results")
    excel_live.write_row(fs, SETTINGS, {"id": "1", "title": "=SUM(A1:A2)", "result": "pass"})
    cell = openpyxl.load_workbook(tmp_path / "f.xlsx")["Results"]["B3"]
    assert cell.data_type == "s" and cell.value == "=SUM(A1:A2)"


def test_run_log_refuses_repeats_the_video_would_refuse(tmp_path):
    log = tmp_path / "run.jsonl"
    run_log.append(log, "start", now=at(0), ticket="I", title="t")
    run_log.append(log, "stage-start", now=at(1), stage="Ticket in")
    with pytest.raises(SystemExit):
        run_log.append(log, "stage-start", now=at(2), stage="Read with SOP")   # two stages at once
    run_log.append(log, "stage-end", now=at(3), stage="Ticket in")
    with pytest.raises(SystemExit):
        run_log.append(log, "stage-start", now=at(4), stage="Ticket in")       # same stage twice
    run_log.append(log, "stage-start", now=at(5), stage="Run checks")
    run_log.append(log, "check", now=at(6), id="3", title="x", kind="screen", result="fail")
    with pytest.raises(SystemExit):
        run_log.append(log, "check", now=at(7), id="3", title="x", kind="screen", result="pass")
    run_log.append(log, "check", now=at(8), id="3b", title="x again", kind="screen", result="pass")


# ---------- database: read only ----------
import db_query  # noqa: E402


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM sales WHERE region = 'North'",
    "with t as (select region, sum(amount) a from sales group by region) select * from t",
    "SELECT last_update, created_at, next_date FROM orders",
    "SELECT * FROM notes WHERE text = 'please delete this row'",
    "SELECT [set], [use] FROM settings_table",
    "SELECT region,\n  SUM(amount)\nFROM sales\nGROUP BY region",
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
    "SELECT 1 -- just a note",
    "",
    # found by the review: comment markers inside quotes or brackets hid the rest from the old check
    "SELECT '--' DROP TABLE sales",
    "SELECT '--' EXEC xp_cmdshell 'dir'",
    "SELECT 1 AS [--] UPDATE sales SET amount = 0",
    "SELECT '/*'; DELETE FROM sales; SELECT '*/'",
    # found by the review: words the old list missed (T-SQL needs no semicolons)
    "SELECT 1 DISABLE TRIGGER ALL ON DATABASE",
    "SELECT * FROM OPENQUERY(LinkedSrv, 'UPDATE t SET a=1')",
    "SELECT NEXT VALUE FOR dbo.seq",
    "SELECT * FROM sales WITH (TABLOCKX, HOLDLOCK) WAITFOR DELAY '01:00:00'",
    "SELECT 1 RECEIVE TOP(1) * FROM q",
    "SELECT 1 SET CONTEXT_INFO 0x01",
    # sqlcmd's own commands and variables
    "SELECT 1\nGO\nDROP TABLE sales",
    "SELECT 1\n:!! dir",
    "SELECT $(evil)",
    "PRINT 'hello'",
    "RAISERROR('x', 16, 1)",
])
def test_anything_that_could_write_is_refused(sql):
    with pytest.raises(SystemExit):
        db_query.check_read_only(sql)


def test_command_needs_a_query_slot_and_puts_the_query_there():
    with pytest.raises(SystemExit):
        db_query.build_command({"db_command": ["sqlcmd", "-Q"]}, "SELECT 1")
    assert db_query.build_command({"db_command": ["sqlcmd", "-E", "-Q", "{query}"]}, "SELECT 1") == \
        ["sqlcmd", "-E", "-Q", "SELECT 1"]
