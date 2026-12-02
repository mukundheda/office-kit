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


def test_skips_git_and_output_but_not_hidden_files(tmp_path):
    for d in (".git", "out"):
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
