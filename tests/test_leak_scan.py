"""The leak scan must catch each kind of leak (a planted one per rule) and pass a clean folder.
Planted strings are built by joining pieces, so this file itself stays clean for the real scan."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import leak_scan  # noqa: E402

PLANTED = {
    "secret key": "key = " + "sk-" + "ant-" + "a1b2c3d4e5f6g7h8i9",
    "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "token": "eyJ" + "hbGciOiJIUzI1" + "." + "eyJzdWIiOiIxMjM0" + ".sig",
    "password in file": "pass" + "word: " + "Summer2026!",
    "email": "write to jane.doe" + "@" + "realmail.net",
    "phone": "call +91 " + "98" + "765 " + "432" + "10",
    "personal folder": "/Us" + "ers/jane/Desktop/x",
}
MORE = [
    ("password in file", "DB_PASS" + "WORD=" + "hunter22x"),
    ("password in file", '{"pass' + 'word": "Summer2026!"}'),
    ("password in file", "AZURE_CLIENT_SEC" + "RET=" + "abc123def456"),
    ("secret key", "AIza" + "SyA1234567890abcdefghijklmnopqrstu"),
    ("secret key", "sk_" + "live_" + "1234567890abcdefgh"),
    ("secret key", "https://hooks.slack" + ".com/services/T000/B000/XXXX"),
    ("personal folder", "c:" + "\\users\\jdoe\\Desktop"),
    ("personal folder", "\\\\fileserver" + "\\home$\\jdoe"),
    ("email", "jane" + "@" + "myexample.com"),
    ("personal folder", "/us" + "ers/jdoe/Desktop"),
    ("phone", "555" + ".123." + "4567"),
    ("phone", "077" + "00 900" + "123"),
]


@pytest.mark.parametrize("rule,line", MORE)
def test_more_leaks_the_review_found_are_caught(tmp_path, rule, line):
    (tmp_path / "notes.md").write_text(line + "\n")
    assert rule in [h[2] for h in leak_scan.scan(tmp_path, leak_scan.BUILT_IN)], line


def test_pictures_and_workbooks_are_listed_to_check_by_hand(tmp_path):
    (tmp_path / "report.xlsx").write_bytes(b"PK\x03\x04\xff\xfe binary")
    hits = leak_scan.scan(tmp_path, leak_scan.BUILT_IN)
    assert [(h[0], h[2]) for h in hits] == [("report.xlsx", "check by hand")]


def test_in_a_git_folder_only_what_git_would_publish_is_scanned(tmp_path):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("out/\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "render.txt").write_text("/Us" + "ers/jane/x")
    (tmp_path / "new.md").write_text("/Us" + "ers/jane/y")
    hits = leak_scan.scan(tmp_path, leak_scan.BUILT_IN)
    assert [h[0] for h in hits] == ["new.md"]


@pytest.mark.parametrize("rule,line", sorted(PLANTED.items()))
def test_each_planted_leak_is_caught(tmp_path, rule, line):
    (tmp_path / "notes.md").write_text("fine line\n" + line + "\n")
    hits = leak_scan.scan(tmp_path, leak_scan.BUILT_IN)
    assert rule in [h[2] for h in hits], hits
    assert all(h[1] == 2 for h in hits if h[2] == rule)


def test_private_words_are_whole_word_any_case_and_in_file_names(tmp_path):
    words = tmp_path / "words.txt"
    words.write_text("# comment\nacme corp\nre:\\bZZ-\\d+\n")
    kit = tmp_path / "kit"
    kit.mkdir()
    (kit / "a.md").write_text("Made for ACME Corp.\nticket ZZ-12 here\nacmecorporate is fine\n")
    (kit / "acme corp notes.txt").write_text("clean\n")
    hits = leak_scan.scan(kit, leak_scan.load_words(words))
    assert sorted((h[0], h[1]) for h in hits) == [("a.md", 1), ("a.md", 2), ("acme corp notes.txt", 0)]


def test_clean_text_and_allowed_examples_pass(tmp_path):
    (tmp_path / "ok.md").write_text(
        "Set excel_template to the path of your template.\n"
        "password: <your password, never written here>\n"
        "Contact: someone" + "@" + "example.com\n"
        "Folder: %USERPROFILE%\\.claude\\skills\n"
        "Version 1.2.3 and 2026-01-05 09:00\n")
    assert leak_scan.scan(tmp_path, leak_scan.BUILT_IN) == []


def test_outside_git_skips_only_tool_folders_and_scans_hidden_files(tmp_path):
    for d in (".pytest_cache", "__pycache__"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "x.txt").write_text("call +91 " + "98" + "765 " + "432" + "10")
    (tmp_path / ".env").write_text("api_key=" + "abcd1234efgh")
    hits = leak_scan.scan(tmp_path, leak_scan.BUILT_IN)
    assert [h[0] for h in hits] == [".env"]


def test_exit_code_is_one_on_a_hit(tmp_path):
    (tmp_path / "a.md").write_text("/Us" + "ers/jane/x")
    assert leak_scan.main([str(tmp_path)]) == 1
    (tmp_path / "a.md").write_text("clean")
    assert leak_scan.main([str(tmp_path)]) == 0
