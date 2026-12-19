"""Tests for the local presentation page (latest.html)."""

from __future__ import annotations

import os
import sys
from html.parser import HTMLParser
from unittest import mock

import pytest

import last30days as cli
from lib import env
from lib import html_render as presentation
from tests.test_html_render import _report


@pytest.fixture(autouse=True)
def _no_presentation_env(monkeypatch):
    monkeypatch.delenv(presentation.PRESENTATION_FILE_ENV, raising=False)


def _parses(document: str) -> None:
    parser = HTMLParser()
    parser.feed(document)
    parser.close()
    assert document.rstrip().endswith("</html>")


def test_default_path_sits_beside_report_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(env, "CONFIG_DIR", tmp_path)
    assert presentation.presentation_path({}) == tmp_path / "latest.html"


@pytest.mark.parametrize("value", ["off", "", "0", "false"])
def test_setting_off_disables(monkeypatch, tmp_path, value):
    monkeypatch.setattr(env, "CONFIG_DIR", tmp_path)
    monkeypatch.setenv(presentation.PRESENTATION_FILE_ENV, value)
    assert presentation.presentation_path({}) is None


def test_config_file_value_names_the_path(monkeypatch, tmp_path):
    monkeypatch.setattr(env, "CONFIG_DIR", tmp_path)
    target = tmp_path / "elsewhere" / "brief.html"
    config = {presentation.PRESENTATION_FILE_ENV: str(target)}
    assert presentation.presentation_path(config) == target


def test_no_config_dir_and_no_setting_disables(monkeypatch):
    monkeypatch.setattr(env, "CONFIG_DIR", None)
    assert presentation.presentation_path({}) is None


def test_renders_stories_stats_and_pending_synthesis():
    document = presentation.render_presentation(
        _report("AI agents", ["OpenClaw ships containers", "Skills marketplace grows"])
    )
    _parses(document)
    assert "<title>last30days · AI agents</title>" in document
    assert "OpenClaw ships containers" in document
    assert 'href="https://example.test/1"' in document
    assert "items found" in document
    assert "The written report is not on this page yet" in document
    assert "replaced by your next search" in document


def test_synthesis_is_rendered_and_escaped():
    synthesis = (
        "What I learned:\n\n"
        "**Big shift** - agents ship, per [source](https://example.test/a).\n\n"
        "KEY PATTERNS from the research:\n"
        "1. <script>alert(1)</script> stays text\n"
        "2. [bad](javascript:alert(1)) is not a link\n"
    )
    document = presentation.render_presentation(
        _report("AI agents", ["One story"]), synthesis_md=synthesis
    )
    _parses(document)
    assert "<h2>What I learned</h2>" in document
    assert 'href="https://example.test/a"' in document
    assert "<script>" not in document
    assert 'href="javascript' not in document
    assert "not on this page yet" not in document


def test_source_text_is_escaped():
    report = _report("AI agents", ['<img src=x onerror="alert(1)">'])
    document = presentation.render_presentation(report)
    assert "<img src=x" not in document
    assert "&lt;img src=x" in document


def test_comparison_renders_one_story_section_per_entity():
    first = _report("Alpha", ["Alpha news"])
    second = _report("Beta", ["Beta news"])
    document = presentation.render_presentation(first, [("Alpha", first), ("Beta", second)])
    _parses(document)
    assert "<title>last30days · Alpha vs Beta</title>" in document
    assert "Stories · Alpha" in document
    assert "Stories · Beta" in document


def test_write_replaces_previous_file(tmp_path):
    target = tmp_path / "latest.html"
    presentation.write_presentation(target, _report("First topic", ["First story"]))
    presentation.write_presentation(target, _report("Second topic", ["Second story"]))
    content = target.read_text(encoding="utf-8")
    assert "Second topic" in content
    assert "First topic" not in content
    assert [path.name for path in tmp_path.iterdir()] == ["latest.html"]
    if os.name != "nt":
        assert target.stat().st_mode & 0o777 == 0o600


def test_presentation_flag_requires_cached_report(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", [
        "last30days.py", "OpenClaw", "--presentation", "--synthesis-file", str(tmp_path / "s.md"),
    ])
    with pytest.raises(SystemExit) as raised:
        cli.main()
    assert raised.value.code == 2


def test_cached_presentation_rewrites_page_with_synthesis(monkeypatch, tmp_path, capsys):
    target = tmp_path / "out" / "latest.html"
    monkeypatch.setenv(presentation.PRESENTATION_FILE_ENV, str(target))
    assert cli._write_last_run("OpenClaw", _report("OpenClaw", ["OpenClaw ships containers"]))
    synthesis = tmp_path / "synthesis.md"
    synthesis.write_text("What I learned:\n\n**Fresh take** - written by the model.\n", encoding="utf-8")
    research = mock.Mock(side_effect=AssertionError("presentation must not research"))
    monkeypatch.setattr(cli.pipeline, "run", research)
    monkeypatch.setattr(sys, "argv", [
        "last30days.py", "OpenClaw", "--cached-report", "--presentation",
        "--synthesis-file", str(synthesis),
    ])

    assert cli.main() == 0
    assert capsys.readouterr().out.strip() == target.resolve().as_uri()
    content = target.read_text(encoding="utf-8")
    assert "Fresh take" in content
    assert "OpenClaw ships containers" in content
    research.assert_not_called()


def test_presentation_flag_is_documented():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    assert "--presentation" in {flag for action in cli.build_parser()._actions for flag in action.option_strings}
    configuration = (root / "CONFIGURATION.md").read_text(encoding="utf-8")
    assert presentation.PRESENTATION_FILE_ENV in configuration
    assert "--presentation" in configuration


def test_refresh_step_quotes_the_topic_and_names_the_flags():
    import argparse

    step = cli._presentation_refresh_step(argparse.Namespace(topic=["it's", "here"]))
    assert "--cached-report --presentation --synthesis-file" in step
    assert "'it'\"'\"'s here'" in step
    assert "Never re-research" in step


def test_research_run_writes_page_and_checklist_names_the_refresh(monkeypatch, tmp_path, capsys):
    target = tmp_path / "latest.html"
    monkeypatch.setenv(presentation.PRESENTATION_FILE_ENV, str(target))
    monkeypatch.delenv("LAST30DAYS_NO_REPORT_CHECKLIST", raising=False)
    monkeypatch.setattr(sys, "argv", ["last30days.py", "claude code", "--mock", "--emit=compact"])

    assert cli.main() == 0
    out = capsys.readouterr().out
    assert target.exists()
    assert "not on this page yet" in target.read_text(encoding="utf-8")
    last_line = out.rstrip().splitlines()[-1]
    assert last_line.startswith("• The report ends on")
    assert "--cached-report --presentation --synthesis-file" in last_line
    assert "🖥️ Presentation: <file:// link>" in last_line
