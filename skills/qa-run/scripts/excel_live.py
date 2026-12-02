"""Write QA results into his Excel template, live, so the open workbook redraws row by row.

On Windows with Excel installed it drives Excel itself (pywin32), so each row appears in the open window
the moment a check finishes. Without Excel it writes the file with openpyxl instead and says so: the
results are the same, but nothing redraws live.

Usage:
    python excel_live.py open  <settings.json> <run file .xlsx>      copy the template, open it in Excel
    python excel_live.py row   <settings.json> <run file .xlsx> --id 1 --title "..." --kind screen --result pass --seconds 12.5 [--note "..."]
    python excel_live.py close <settings.json> <run file .xlsx>      save (and leave it open for him)

Settings used (from his settings file): excel_template, excel_sheet, excel_first_row, excel_columns
(a map from field name to column letter, e.g. {"id": "A", "title": "B", "result": "D"}).
Fields: id, title, kind, result, seconds, note, time (clock time the row was written).
"""
import argparse
import datetime
import json
import pathlib
import shutil
import sys

FIELDS = ("id", "title", "kind", "result", "seconds", "note", "time")
NEEDED = ("excel_template", "excel_sheet", "excel_first_row", "excel_columns")
FALLBACK_NOTE = "Excel is not reachable, so the file is written directly and will not redraw live."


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

    def __init__(self, run_file, sheet, excel=None):
        if excel is None:
            import win32com.client  # only on Windows with pywin32
            excel = win32com.client.Dispatch("Excel.Application")
        excel.Visible = True
        excel.ScreenUpdating = True
        excel.UserControl = True   # Excel stays open for him after this script ends
        self.excel = excel
        self.book = self._find_open(run_file) or excel.Workbooks.Open(str(run_file))
        self.sheet = self.book.Worksheets(sheet)

    def _find_open(self, run_file):
        want = str(pathlib.Path(run_file).resolve()).lower()
        for i in range(1, self.excel.Workbooks.Count + 1):
            b = self.excel.Workbooks(i)
            if str(b.FullName).lower() == want:
                return b
        return None

    def get(self, row, col):
        return self.sheet.Cells(row, col).Value

    def set(self, row, col, value):
        self.sheet.Cells(row, col).Value = value

    def show(self, row, col):
        self.sheet.Activate()
        self.sheet.Cells(row, col).Select()   # moves the view to the new row as it fills

    def save(self):
        self.book.Save()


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
        self.sheet.cell(row=row, column=col).value = value

    def show(self, row, col):
        pass

    def save(self):
        self.book.save(self.path)


def open_sheet(run_file, sheet, excel=None, prefer_excel=True):
    """Excel itself when it can be reached, else the file. Returns (sheet, live?)."""
    if prefer_excel:
        try:
            return ComSheet(run_file, sheet, excel=excel), True
        except Exception as e:  # no pywin32, no Excel, or Excel refused
            print("%s (%s)" % (FALLBACK_NOTE, e.__class__.__name__), file=sys.stderr)
    return FileSheet(run_file, sheet), False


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
        print("%s %s%s" % ("opened" if a.cmd == "open" else "saved", a.run_file, "" if live else " (file only, not live)"))


if __name__ == "__main__":
    main(sys.argv[1:])
