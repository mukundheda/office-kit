"""Write QA results into your Excel template, live, so the open workbook redraws row by row.

On Windows with Excel installed it drives Excel itself (pywin32), so each row appears in the open window
the moment a check finishes. Only when Excel cannot be reached at all does it write the file with openpyxl
instead, and it says so: the results are the same, but nothing redraws live. While Excel holds the file,
it never falls back (that would lose rows); if Excel stays busy it stops and says why.

Usage:
    python excel_live.py open  <settings.json> <run file .xlsx>      copy the template, open it in Excel
    python excel_live.py row   <settings.json> <run file .xlsx> --id 1 --title "..." --kind screen --result pass --seconds 12.5 [--note "..."]
    python excel_live.py close <settings.json> <run file .xlsx>      save (and leave it open on screen)

Settings used (from your settings file): excel_template, excel_sheet, excel_first_row, excel_columns
(a map from field name to column letter, e.g. {"id": "A", "title": "B", "result": "D"}).
Fields: id, title, kind, result, seconds, note, time (clock time the row was written).
"""
import argparse
import datetime
import json
import os
import pathlib
import shutil
import sys
import time

FIELDS = ("id", "title", "kind", "result", "seconds", "note", "time")
NEEDED = ("excel_template", "excel_sheet", "excel_first_row", "excel_columns")
FALLBACK_NOTE = "Excel is not reachable, so the file is written directly and will not redraw live."
BUSY = {0x8001010A - 2**32, 0x80010001 - 2**32}   # Excel is busy (a cell is being edited, a dialog is open): try again
BUSY_WAIT = 30


def as_text(value):
    """Text that starts like a formula (=, +, -, @) is stored as text, never run as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _hresult(e):
    code = getattr(e, "hresult", None)
    if code is None and getattr(e, "args", None):
        code = e.args[0]
    return code


def retry_busy(fn, wait=BUSY_WAIT, sleep=time.sleep):
    """Run fn; while Excel says it is busy, tell the user once and keep trying for up to `wait` seconds."""
    told, waited = False, 0.0
    while True:
        try:
            return fn()
        except Exception as e:
            if _hresult(e) not in BUSY:
                raise
            if waited >= wait:
                raise SystemExit("Excel stayed busy for %d seconds. Click out of the cell (or close the dialog) "
                                 "in Excel, then run this row again. Nothing was written." % wait)
            if not told:
                print("Excel is busy: please click out of the cell you are typing in.", file=sys.stderr)
                told = True
            sleep(1.0)
            waited += 1.0


def _connect_excel():
    import win32com.client  # only on Windows with pywin32
    try:
        return win32com.client.GetActiveObject("Excel.Application")
    except Exception:
        return win32com.client.Dispatch("Excel.Application")


def load_settings(path):
    s = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    missing = [k for k in NEEDED if k not in s]
    if missing:
        raise SystemExit("settings file is missing: %s" % ", ".join(missing))
    bad = [k for k in s["excel_columns"] if k not in FIELDS]
    if bad:
        raise SystemExit("excel_columns has unknown fields %s; known: %s" % (bad, ", ".join(FIELDS)))
    if "id" not in s["excel_columns"]:
        raise SystemExit("excel_columns needs an 'id' column, it is how the next empty row is found")
    return s


def col_index(letter):
    n = 0
    for ch in letter.upper():
        if not "A" <= ch <= "Z":
            raise SystemExit("not a column letter: %s" % letter)
        n = n * 26 + ord(ch) - 64
    return n


class ComSheet:
    """The sheet inside the running Excel. Each write shows up in the open window at once."""

    def __init__(self, run_file, sheet, excel):
        excel.Visible = True
        excel.ScreenUpdating = True
        excel.UserControl = True   # Excel stays open for the user after this script ends
        self.excel = excel
        self.book = retry_busy(lambda: self._find_open(run_file)) or retry_busy(
            lambda: excel.Workbooks.Open(str(run_file)))
        self.sheet = retry_busy(lambda: self.book.Worksheets(sheet))

    def _find_open(self, run_file):
        """The run file if Excel already has it open. Matched by the same file on disk, or else by name,
        because OneDrive and mapped drives give Excel a different-looking path for the same file."""
        run_file = pathlib.Path(run_file)
        by_name = None
        for i in range(1, self.excel.Workbooks.Count + 1):
            b = self.excel.Workbooks(i)
            full = str(b.FullName)
            try:
                if os.path.samefile(full, str(run_file)):
                    return b
            except OSError:
                pass
            if str(b.Name).lower() == run_file.name.lower():
                by_name = b
        return by_name

    def get(self, row, col):
        return retry_busy(lambda: self.sheet.Cells(row, col).Value)

    def set(self, row, col, value):
        def put():
            self.sheet.Cells(row, col).Value = as_text(value)
        retry_busy(put)

    def show(self, row, col):
        def go():
            self.sheet.Activate()
            self.sheet.Cells(row, col).Select()   # moves the view to the new row as it fills
        retry_busy(go)

    def front(self):
        retry_busy(lambda: self.book.Activate())

    def save(self):
        retry_busy(lambda: self.book.Save())


class FileSheet:
    """Fallback: the workbook file, written with openpyxl. Nothing redraws live."""

    def __init__(self, run_file, sheet):
        import openpyxl
        self.path = pathlib.Path(run_file)
        self.book = openpyxl.load_workbook(self.path)
        if sheet not in self.book.sheetnames:
            raise SystemExit("sheet '%s' not in the template; it has: %s" % (sheet, ", ".join(self.book.sheetnames)))
        self.sheet = self.book[sheet]

    def get(self, row, col):
        return self.sheet.cell(row=row, column=col).value

    def set(self, row, col, value):
        cell = self.sheet.cell(row=row, column=col)
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"   # never a formula, even if it starts with "="

    def show(self, row, col):
        pass

    def front(self):
        pass

    def save(self):
        self.book.save(self.path)


def open_sheet(run_file, sheet, excel=None, connect=_connect_excel):
    """Excel itself when it can be reached, else the file. Returns (sheet, live?).
    Only a failure to reach Excel at all falls back to the file; once Excel is there, its errors stop the run."""
    if excel is None:
        try:
            excel = connect()
        except Exception as e:  # no pywin32 or no Excel on this machine
            print("%s (%s)" % (FALLBACK_NOTE, e.__class__.__name__), file=sys.stderr)
            return FileSheet(run_file, sheet), False
    return ComSheet(run_file, sheet, excel), True


def next_empty_row(sheet, first_row, id_col, limit=10000):
    row = first_row
    while row < first_row + limit:
        v = sheet.get(row, id_col)
        if v is None or str(v).strip() == "":
            return row
        row += 1
    raise SystemExit("no empty row found in %d rows" % limit)


def write_row(sheet, settings, values):
    cols = {k: col_index(v) for k, v in settings["excel_columns"].items()}
    row = next_empty_row(sheet, int(settings["excel_first_row"]), cols["id"])
    values = dict(values)
    values.setdefault("time", datetime.datetime.now().strftime("%H:%M:%S"))
    for field, col in cols.items():
        if field in values and values[field] not in (None, ""):
            sheet.set(row, col, values[field])
    sheet.show(row, cols["id"])
    sheet.save()
    return row


def start_run_file(settings, run_file):
    template = pathlib.Path(settings["excel_template"]).expanduser()
    if not template.exists():
        raise SystemExit("template not found: %s (set excel_template in the settings file)" % template)
    run_file = pathlib.Path(run_file)
    if run_file.exists():
        raise SystemExit("run file already exists, pick a new name so a past run is never overwritten: %s" % run_file)
    run_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(template, run_file)
    return run_file


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("cmd", choices=("open", "row", "close"))
    p.add_argument("settings")
    p.add_argument("run_file")
    for f in ("id", "title", "kind", "result", "note"):
        p.add_argument("--" + f, default="")
    p.add_argument("--seconds", type=float)
    a = p.parse_args(argv)
    s = load_settings(a.settings)
    if a.cmd == "open":
        start_run_file(s, a.run_file)
    sheet, live = open_sheet(pathlib.Path(a.run_file).resolve(), s["excel_sheet"])
    if a.cmd == "row":
        if not a.id or not a.result:
            raise SystemExit("row needs --id and --result")
        vals = {f: getattr(a, f) for f in ("id", "title", "kind", "result", "note")}
        vals["seconds"] = a.seconds
        row = write_row(sheet, s, vals)
        print("row %d written%s" % (row, "" if live else " (file only, not live)"))
    else:
        sheet.save()
        sheet.front()   # bring the workbook to the front for the user
        print("%s %s%s" % ("opened" if a.cmd == "open" else "saved", a.run_file, "" if live else " (file only, not live)"))


if __name__ == "__main__":
    main(sys.argv[1:])
