"""Leak scan: run before anything in this folder is made public.

It looks through every file name and every text file for things that must never be published:
keys and tokens, passwords written into files, email addresses, phone numbers, personal folder paths,
plus any word from a private list you keep OUTSIDE this folder (company, client and people names).

Usage:
    python tools/leak_scan.py [folder] [--words <private word list>]
Exit code 0 means nothing found; 1 means something was found (each hit is printed). Files that are not
text (pictures, workbooks, videos) are listed as "check by hand", because their insides cannot be read here.
People's names are only caught if they are in your word list, and git history is not scanned: start a
public repo from a clean first commit.

Word list format: one word or phrase per line, matched as a whole word, any case.
A line starting with "re:" is a regular expression. Lines starting with "#" are ignored.
"""
import argparse
import pathlib
import re
import subprocess
import sys

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules"}
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "noreply.anthropic.com")

BUILT_IN = [
    ("secret key", re.compile(r"(sk-[A-Za-z0-9_-]{16,}|sk_live_[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|"
                              r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|xox[abpr]-[A-Za-z0-9-]{10,}|"
                              r"hooks\.slack\.com/services/\S+)")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.")),
    # also DB_PASSWORD=..., "password": "...", client_secret: ...
    ("password in file", re.compile(r"(?i)(password|passwd|pwd|secret|api[_-]?key|token)[\"']?\s*[:=]\s*[\"']?"
                                    r"(?!<|\$|%|\{|your\b|none\b|null\b)[^\s\"',}]{4,}")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")),
    ("phone", re.compile(r"(?<![\w.])(\+\d{1,3}[\s.-]?\d[\d\s.-]{7,}\d|\d{10,11}|\d{5}[\s-]\d{5}|0\d{4}\s\d{6}|"
                         r"\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4})(?![\w.])")),
    ("personal folder", re.compile(r"(?i)(/Users/[a-z]|/home/[a-z]|[a-z]:\\\\?users\\\\?(?!public|<|%|\{)[a-z]|"
                                   r"\\\\[a-z0-9.-]+\\[a-z0-9$_.-]+\\)")),
]


def _email_allowed(domain):
    domain = domain.lower()
    return any(domain == d or domain.endswith("." + d) for d in ALLOWED_EMAIL_DOMAINS)


def load_words(path):
    rules = []
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("re:"):
            rules.append(("private word", re.compile(line[3:], re.I)))
        else:
            rules.append(("private word", re.compile(r"(?<![A-Za-z0-9])" + re.escape(line) + r"(?![A-Za-z0-9])", re.I)))
    return rules


def files(root):
    """Every file that would be shared. In a git folder that is what git would publish (tracked files plus
    new ones not ignored); elsewhere, everything."""
    if (root / ".git").exists():
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, check=True).stdout.decode("utf-8")
        for rel in sorted(set(x for x in out.split("\0") if x)):
            p = root / rel
            if p.is_file():
                yield p
        return
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.is_file():
            yield p


def scan(root, rules):
    """Hits as (file, line, rule, text). A file that is not text (a picture, a workbook, a video) cannot be
    read here, so it is a hit too: 'check by hand'. Nothing is passed over silently."""
    hits = []
    root = pathlib.Path(root).resolve()
    for p in files(root):
        rel = p.relative_to(root).as_posix()
        for name, rx in rules:
            m = rx.search(rel)
            if m:
                hits.append((rel, 0, name, m.group(0)))
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            hits.append((rel, 0, "check by hand", "not text (picture, workbook, video?): open it and look"))
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for name, rx in rules:
                for m in rx.finditer(line):
                    if name == "email" and _email_allowed(m.group(1)):
                        continue
                    hits.append((rel, n, name, m.group(0)))
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", nargs="?", default=".")
    ap.add_argument("--words", help="private word list kept outside this folder")
    a = ap.parse_args(argv)
    rules = list(BUILT_IN)
    if a.words:
        rules += load_words(a.words)
    hits = scan(a.folder, rules)
    root = pathlib.Path(a.folder).resolve()
    for rel, n, name, text in hits:
        print("%s:%d  %s  %r" % (rel, n, name, text))
    print("%d file(s) scanned, %d hit(s)%s" % (sum(1 for _ in files(root)), len(hits),
                                                "" if a.words else ", no private word list given"))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
