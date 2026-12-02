"""Run one read-only database query through the command set in the settings file.

The login is already read-only; this is a second lock. It refuses anything that is not a plain read
(SELECT or WITH ... SELECT), so a slip can never change data, even if the login were wrong.

Usage:
    python db_query.py <settings.json> "SELECT COUNT(*) FROM sales WHERE region = 'North'"

Setting used: db_command, a list of the command's parts with {query} where the query goes, e.g.
    ["sqlcmd", "-S", "server-name", "-d", "database-name", "-E", "-W", "-Q", "{query}"]
(-E signs in with the Windows login, so no password is stored anywhere.)
"""
import json
import pathlib
import re
import subprocess
import sys

WRITE_WORDS = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|exec|execute|grant|revoke|deny|into|"
    r"backup|restore|dbcc|shutdown|kill|openrowset|opendatasource|bulk|sp_\w+|xp_\w+)\b", re.I)


def strip_comments_and_strings(sql):
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"--[^\n]*", " ", sql)
    return re.sub(r"'(?:[^']|'')*'", "''", sql)   # words inside quoted text are data, not commands


def check_read_only(sql):
    bare = strip_comments_and_strings(sql).strip().rstrip(";").strip()
    if not bare:
        raise SystemExit("empty query")
    if ";" in bare:
        raise SystemExit("one statement at a time")
    if not re.match(r"(?i)^(select|with)\b", bare):
        raise SystemExit("only SELECT (or WITH ... SELECT) queries are allowed")
    m = WRITE_WORDS.search(bare)
    if m:
        raise SystemExit("refused: '%s' could change data; this run is read only" % m.group(0))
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
    r = subprocess.run(build_command(settings, sql), capture_output=True, text=True, timeout=300)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
