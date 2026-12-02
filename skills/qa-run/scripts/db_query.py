"""Run one read-only database query through the command set in the settings file.

The login is already read-only; this is a second lock. It refuses anything that is not a plain read
(SELECT or WITH ... SELECT), so a slip can never change data, even if the login were wrong.

Usage:
    python db_query.py <settings.json> "SELECT COUNT(*) FROM sales WHERE region = 'North'"

Setting used: db_command, a list of the command's parts with {query} where the query goes, e.g.
    ["sqlcmd", "-S", "server-name", "-d", "database-name", "-E", "-W", "-x", "-f", "65001", "-Q", "{query}"]
(-E signs in with the Windows login, so no password is stored anywhere; -x turns off sqlcmd variables;
-f 65001 reads and writes UTF-8.) The real lock is the login: it should only have read rights
(db_datareader). This script is a second lock, never the only one.
"""
import json
import pathlib
import re
import subprocess
import sys

WRITE_WORDS = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|exec|execute|grant|revoke|deny|into|"
    r"backup|restore|dbcc|shutdown|kill|openrowset|opendatasource|openquery|openxml|bulk|disable|enable|"
    r"receive|send|waitfor|set|declare|use|begin|commit|rollback|save|reconfigure|checkpoint|next|"
    r"tablockx|xlock|updlock|holdlock|sp_\w+|xp_\w+)\b", re.I)
# Refused anywhere in the text, even inside quotes: comment markers, statement breaks, and sqlcmd's own
# commands and variables. A plain read never needs them, and refusing them outright is simpler to trust
# than trying to tell a quoted "--" from a real one.
NEVER = (("--", "comment marker"), ("/*", "comment marker"), ("*/", "comment marker"), (";", "statement break"),
         ("$(", "sqlcmd variable"), ("\\\\", "network path"))


def strip_strings(sql):
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)          # 'text' is data, not commands
    return re.sub(r"\[[^\]]*\]", "[x]", sql)              # [column name] too


def check_read_only(sql):
    bare = sql.strip()
    if not bare:
        raise SystemExit("empty query")
    for mark, what in NEVER:
        if mark in bare:
            raise SystemExit("refused: '%s' (%s) is not allowed in a read-only check" % (mark, what))
    for line in bare.splitlines():
        if re.match(r"(?i)^\s*(go\b|:|!!)", line):
            raise SystemExit("refused: batch or sqlcmd command line: %s" % line.strip())
    words = strip_strings(bare)
    if not re.match(r"(?i)^(select|with)\b", words):
        raise SystemExit("only SELECT (or WITH ... SELECT) queries are allowed")
    m = WRITE_WORDS.search(words)
    if m:
        raise SystemExit("refused: '%s' could change data or hold locks; this run is read only" % m.group(0))
    return bare


def build_command(settings, sql):
    cmd = settings.get("db_command")
    if not cmd or not isinstance(cmd, list) or not any("{query}" in part for part in cmd):
        raise SystemExit("set db_command in the settings file: a list with {query} where the query goes")
    return [part.replace("{query}", sql) for part in cmd]


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 2:
        raise SystemExit(__doc__)
    settings = json.loads(pathlib.Path(argv[0]).read_text(encoding="utf-8"))
    sql = argv[1]
    check_read_only(sql)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = subprocess.run(build_command(settings, sql), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
