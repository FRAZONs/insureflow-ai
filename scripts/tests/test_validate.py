"""Self-tests for the validation harness (scripts/validate.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("validate", Path(__file__).resolve().parent.parent / "validate.py")
validate = importlib.util.module_from_spec(_SPEC)
sys.modules["validate"] = validate  # dataclasses look the module up while the class is built
_SPEC.loader.exec_module(validate)


def test_parse_frontmatter_reads_flat_keys():
    text = "---\nname: backend-agent\ndescription: 'Builds services'\n---\nbody"
    assert validate.parse_frontmatter(text) == {"name": "backend-agent", "description": "Builds services"}


@pytest.mark.parametrize("text", ["no frontmatter", "---\nname: x\n"])
def test_parse_frontmatter_rejects_missing_or_unterminated_block(text):
    assert validate.parse_frontmatter(text) is None


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("-----BEGIN RSA " + "PRIVATE KEY-----", "private key block"),
        ("key = 'sk-ant-" + "a" * 30 + "'", "Anthropic API key"),
        ("AKIA" + "ABCDEFGHIJKLMNOP", "AWS access key id"),
        ("ghp_" + "x" * 36, "GitHub token"),
    ],
)
def test_find_secrets_detects_known_formats(text, label):
    assert label in validate.find_secrets(text)


def test_find_secrets_ignores_placeholders():
    assert validate.find_secrets("ANTHROPIC_API_KEY=\nJWT_PRIVATE_KEY=change-me\n") == []


def test_env_template_flags_only_non_placeholder_sensitive_values():
    text = "\n".join(
        [
            "APP_ENV=development",
            "DB_PASSWORD=change-me",
            "ANTHROPIC_API_KEY=",
            "SERVICE_SECRET=hunter2  # real value",
            "LOG_LEVEL=INFO",
        ]
    )
    assert validate.non_placeholder_env_secrets(text) == ["SERVICE_SECRET"]


def test_list_mode_runs_no_checks(capsys):
    assert validate.main(["--list"]) == 0
    out = capsys.readouterr().out
    assert "[project] docs" in out
    assert "Summary" not in out


def test_unknown_service_is_an_error():
    assert validate.main(["--service", "does-not-exist-service"]) == 2


def test_crashing_check_is_reported_as_fail(monkeypatch, capsys):
    def boom():
        raise RuntimeError("kaboom")

    monkeypatch.setattr(validate, "build_checks", lambda: [validate.Check("boom", "project", boom)])
    assert validate.main([]) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out
    assert "kaboom" in out
