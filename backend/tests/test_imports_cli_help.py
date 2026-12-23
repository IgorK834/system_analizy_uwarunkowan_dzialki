"""``--help`` każdego polecenia importu działa (argparse formatuje ``%`` w tekstach pomocy)."""

from __future__ import annotations

import argparse

import pytest

from app.modules.imports.api import cli


def _help(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    with pytest.raises(SystemExit) as exit_info:
        cli.parse_args([*argv, "--help"])
    assert exit_info.value.code == 0
    return " ".join(capsys.readouterr().out.split())


def test_pog_national_help_shows_literal_percent_signs(capsys: pytest.CaptureFixture[str]) -> None:
    text = _help(capsys, "pog-national")
    assert "> 10% aktywnych aktów naraz" in text
    assert "o ponad 50%." in text


def test_every_subcommand_prints_help(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    names: list[str] = []
    original = argparse._SubParsersAction.add_parser

    def record(self: argparse._SubParsersAction, name: str, **kwargs: object):  # type: ignore[no-untyped-def]
        names.append(name)
        return original(self, name, **kwargs)

    monkeypatch.setattr(argparse._SubParsersAction, "add_parser", record)
    _help(capsys)
    commands = tuple(dict.fromkeys(names))
    assert "pog-national" in commands
    for name in commands:
        assert f" {name} " in _help(capsys, name)
