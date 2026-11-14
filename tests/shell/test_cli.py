"""Tests for the shell CLI module."""

from __future__ import annotations

import typing

from arborinth.cli import main

if typing.TYPE_CHECKING:
    import pathlib

    import click.testing
    import pytest

    from arborinth import Workspace


class TestShellCommand:
    """Tests for the `shell` command."""

    def test_shell_help(self, cli_runner: click.testing.CliRunner) -> None:
        """--help should display help message for `shell` command."""
        result = cli_runner.invoke(main, ["shell", "--help"])
        assert result.exit_code == 0
        assert "Run a shell or command in a workspace" in result.stdout
        assert "Usage:" in result.stdout

    def test_shell_default_jail_backend(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`shell` command should default to NONE jail backend."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        # Verify the default is NONE by checking the help output
        result = cli_runner.invoke(main, ["shell", "--help"])
        assert "[default: none]" in result.stdout

        # Verify it works with the default
        result = cli_runner.invoke(
            main,
            ["shell", tmp_workspace.name, "echo", "test"],
        )
        assert result.exit_code == 0

    def test_shell_requires_workspace_name(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_git_repo: pathlib.Path,
    ) -> None:
        """`shell` command should require a workspace name argument."""
        monkeypatch.chdir(tmp_git_repo)
        result = cli_runner.invoke(main, ["shell"])
        assert result.exit_code != 0

    def test_shell_with_nonexistent_workspace(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_git_repo: pathlib.Path,
    ) -> None:
        """`shell` with non-existent workspace should raise error."""
        monkeypatch.chdir(tmp_git_repo)
        result = cli_runner.invoke(main, ["shell", "nonexistent_workspace"])
        assert result.exit_code != 0
        assert "does not exist" in result.output

    def test_shell_with_invalid_workspace_name(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_git_repo: pathlib.Path,
    ) -> None:
        """`shell` with an invalid workspace name should fail without a traceback."""
        monkeypatch.chdir(tmp_git_repo)
        result = cli_runner.invoke(main, ["shell", "../evil"])
        assert result.exit_code != 0
        assert "Error:" in result.output
        assert "cannot contain path separators" in result.output
        assert "Traceback" not in result.output

    def test_shell_with_command(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`shell` with workspace and command should execute the command."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        result = cli_runner.invoke(
            main,
            ["shell", tmp_workspace.name, "echo", "hello"],
        )
        assert result.exit_code == 0

    def test_shell_propates_exit_code(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`shell` should propagate the exit code of the command."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        result = cli_runner.invoke(
            main,
            ["shell", tmp_workspace.name, "false"],
        )
        assert result.exit_code == 1

    def test_shell_env_option_sets_variables(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`--env KEY=VALUE` should set the variable for the command."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        result = cli_runner.invoke(
            main,
            [
                "shell",
                tmp_workspace.name,
                "--env",
                "ARBORINTH_TEST_VAR=hello",
                "--",
                "sh",
                "-c",
                'test "$ARBORINTH_TEST_VAR" = hello',
            ],
        )
        assert result.exit_code == 0

    def test_shell_env_option_rejects_a_value_without_equals(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`--env` without KEY=VALUE should be a usage error."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        result = cli_runner.invoke(
            main,
            ["shell", tmp_workspace.name, "--env", "no-equals-sign", "true"],
        )
        assert result.exit_code != 0

    def test_shell_with_workspace_only(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`shell` with only workspace name should start default shell."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        # When only workspace name is provided, it should start a shell. It
        # tricky to test if the shell is actually started, but it should not
        # fail complaining about missing command, since that is optional.
        result = cli_runner.invoke(
            main,
            ["shell", tmp_workspace.name],
        )
        assert result.exit_code == 0

    def test_shell_mount_option_in_help(
        self, cli_runner: click.testing.CliRunner
    ) -> None:
        """`--help` should show --mount option."""
        result = cli_runner.invoke(main, ["shell", "--help"])
        assert result.exit_code == 0
        assert "--mount" in result.stdout

    def test_shell_with_valid_mount(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`--mount` with a valid mount spec should work."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        result = cli_runner.invoke(
            main,
            [
                "shell",
                tmp_workspace.name,
                "--mount",
                "ro:/nonexistent",
                "echo",
                "test",
            ],
        )
        assert result.exit_code == 0

    def test_shell_with_multiple_mounts(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """Multiple `--mount` options should all be accepted."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        result = cli_runner.invoke(
            main,
            [
                "shell",
                tmp_workspace.name,
                "--mount",
                "ro:/src1:/dest1",
                "--mount",
                "tmpfs:/tmp",
                "echo",
                "test",
            ],
        )
        assert result.exit_code == 0

    def test_shell_with_invalid_mount(
        self,
        monkeypatch: pytest.MonkeyPatch,
        cli_runner: click.testing.CliRunner,
        tmp_workspace: Workspace,
    ) -> None:
        """`--mount` with invalid spec should show clear error."""
        repo_root_path = tmp_workspace.project.repo_root_path
        monkeypatch.chdir(repo_root_path)
        result = cli_runner.invoke(
            main,
            ["shell", tmp_workspace.name, "--mount", "invalid", "echo", "test"],
        )
        assert result.exit_code != 0
        assert "Invalid mount spec" in result.output
