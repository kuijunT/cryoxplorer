import pytest

import cryoxplorer.cli as cli_module


def test_root_help_lists_public_commands(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        cli_module.main(["--help"])

    help_text = capsys.readouterr().out
    assert error.value.code == 0
    assert "CryoXplorer" in help_text
    for command in cli_module.COMMANDS:
        assert command in help_text


def test_root_dispatches_remaining_arguments(monkeypatch) -> None:
    captured = {}

    def fake_main(argv):
        captured["argv"] = argv
        return 7

    help_text, _ = cli_module.COMMANDS["select"]
    monkeypatch.setitem(cli_module.COMMANDS, "select", (help_text, fake_main))

    assert cli_module.main(["select", "--formula", "DyCu", "--top-n", "10"]) == 7
    assert captured["argv"] == ["--formula", "DyCu", "--top-n", "10"]


def test_root_without_command_prints_help(capsys) -> None:
    assert cli_module.main([]) == 0
    assert "CryoXplorer" in capsys.readouterr().out


def test_subcommand_help_is_handled_by_module(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        cli_module.main(["select", "--help"])

    assert error.value.code == 0
    help_text = capsys.readouterr().out
    assert "usage: cryox select" in help_text
    assert "--top-n" in help_text
