from pathlib import Path

import pytest

from tools.safety_lint import main, scan_text

P = Path("x.tsx")


@pytest.mark.parametrize(
    "line",
    [
        "This route is safe today",
        "Safest line down",
        "Showing safer alternatives",
        "Ski it safely",
        "Route safety score: 82",
        "Go/No-Go decision",
        "No-go zone",
        "Conditions: green light",
        "You're good to go",
        "OK to ski",
        "All clear above treeline",
        "Risk-free terrain",
        "No avalanche risk here",
        "Go ski this slope",
        "Recommended route",
    ],
)
def test_forbidden_phrases_are_caught(line):
    bad, _ = scan_text(P, line)
    assert bad, line


@pytest.mark.parametrize(
    "line",
    [
        "Go back",
        "Slope angle 35-40°",
        "Complex terrain (ATES class 3)",
        "Official forecast from the avalanche center",
        "Settings",
        "Download region for offline use",
        "Google Maps",  # 'go' inside a word
        "Saffron color",
    ],
)
def test_neutral_text_passes(line):
    bad, _ = scan_text(P, line)
    assert not bad, line


def test_allow_marker_moves_line_to_exceptions():
    text = "This tool never tells you terrain is safe. // safety-lint: allow (disclaimer)"
    bad, allowed = scan_text(P, text)
    assert not bad
    assert len(allowed) == 1


def test_main_scans_ui_dirs_and_skips_tests(tmp_path, capsys):
    (tmp_path / "web" / "src").mkdir(parents=True)
    (tmp_path / "web" / "src" / "Panel.tsx").write_text("<p>Elevation profile</p>\n")
    (tmp_path / "web" / "src" / "__tests__").mkdir()
    (tmp_path / "web" / "src" / "__tests__" / "lint.test.tsx").write_text("'safe route'\n")
    assert main([str(tmp_path)]) == 0
    (tmp_path / "web" / "src" / "Badge.tsx").write_text("<b>Safe route</b>\n")
    assert main([str(tmp_path)]) == 1
    assert "Badge.tsx:1" in capsys.readouterr().out
