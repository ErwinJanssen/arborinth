"""Tests for the `project` logic module."""

import pathlib
import shutil
import subprocess

import pytest

from arborinth import Workspace, _util
from arborinth.project import logic
from tests import INVALID_WORKSPACE_NAME_INPUTS


class TestProjectInit:
    """Tests for `Project` initialization and validation."""

    def test_default_workdir(self) -> None:
        """`Project` with default workdir should use current working directory."""
        project = logic.Project()
        assert project.workdir == pathlib.Path.cwd()

    def test_explicit_workdir(self, tmp_git_repo: pathlib.Path) -> None:
        """`Project` with explicit workdir should use that path."""
        project = logic.Project(workdir=tmp_git_repo)
        assert project.workdir == tmp_git_repo

    def test_nonexistent_workdir_raises(self) -> None:
        """`Project` with non-existent workdir should raise `ValueError`."""
        with pytest.raises(ValueError, match="must be an existing directory"):
            logic.Project(workdir=pathlib.Path("/nonexistent/path/12345"))

    def test_file_path_raises(self, tmp_path: pathlib.Path) -> None:
        """`Project` with file path (not directory) should raise `ValueError`."""
        # Create a temporary file
        temp_file = tmp_path / "test_file"
        temp_file.touch()
        with pytest.raises(ValueError, match="must be an existing directory"):
            logic.Project(workdir=temp_file)


class TestRepoRootPath:
    """Tests for resolving the Git repository root.

    The repository root is resolved once, when the `Project` is created.
    """

    def test_repo_root_in_git_repo(self, tmp_git_repo: pathlib.Path) -> None:
        """repo_root_path should return correct git root when in a repo."""
        project = logic.Project(workdir=tmp_git_repo)
        root = project.repo_root_path

        # Verify it's a `pathlib.Path`
        assert isinstance(root, pathlib.Path)

        # Verify it looks like a git root (has `.git`)
        assert (root / ".git").is_dir()

    def test_repo_root_from_subdirectory(self, tmp_git_repo: pathlib.Path) -> None:
        """repo_root_path should find root from subdirectory."""
        # Create a subdirectory within the git repo
        subdir = tmp_git_repo / "subdir"
        subdir.mkdir()

        project = logic.Project(workdir=subdir)
        root = project.repo_root_path

        assert isinstance(root, pathlib.Path)
        assert (root / ".git").is_dir()

        # The root should be the git repo root
        assert root == tmp_git_repo

    def test_repo_root_resolved_once(
        self, tmp_git_repo: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """repo_root_path should not run Git again after the project is created."""
        project = logic.Project(workdir=tmp_git_repo)

        def mock_run(*_args: object, **_kwargs: object) -> None:
            message = "git should not be called after the project is created"
            raise AssertionError(message)

        monkeypatch.setattr(subprocess, "run", mock_run)

        assert project.repo_root_path == tmp_git_repo

    def test_repo_root_outside_git_repo_raises(self, tmp_path: pathlib.Path) -> None:
        """`Project` creation should raise RuntimeError when not in a repo."""
        with pytest.raises(
            RuntimeError, match=r"Cannot determine Git root.*Git command failed"
        ):
            logic.Project(workdir=tmp_path)

    def test_repo_root_with_mocked_git_failure(self, tmp_path: pathlib.Path) -> None:
        """`Project` creation should raise when the git command fails."""
        # Create a directory with a .git file (simulating a corrupted repo)
        test_dir = tmp_path / "test"
        test_dir.mkdir()
        (test_dir / ".git").touch()

        with pytest.raises(
            RuntimeError, match=r"Git command failed.*a \.git entry exists"
        ):
            logic.Project(workdir=test_dir)

    def test_repo_root_git_not_installed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
    ) -> None:
        """`Project` creation should raise RuntimeError when git is missing."""

        # Mock subprocess.run to raise FileNotFoundError (git not found)
        def mock_run(*_args: object, **_kwargs: object) -> None:
            message = "git not found"
            raise FileNotFoundError(message)

        monkeypatch.setattr(subprocess, "run", mock_run)

        with pytest.raises(
            RuntimeError, match=r"Cannot determine Git root.*Git is not installed"
        ):
            logic.Project(workdir=tmp_path)


class TestWorkspaceRootPath:
    """Tests for the `workspace_root_path` property."""

    def test_workspace_root_path(self, tmp_project: logic.Project) -> None:
        """`workspace_root_path` should return correct path."""
        expected = tmp_project.repo_root_path / ".arborinth" / "workspaces"
        assert tmp_project.workspace_root_path == expected


class TestInfo:
    """Tests for the `info` property."""

    def test_info_returns_dict(self, tmp_project: logic.Project) -> None:
        """`info` should return a dictionary."""
        info = tmp_project.info
        assert isinstance(info, dict)

    def test_info_contains_project_root(self, tmp_project: logic.Project) -> None:
        """`info` should contain project root path."""
        info = tmp_project.info
        assert "project_root" in info
        assert str(tmp_project.repo_root_path) == info["project_root"]

    def test_info_contains_workspace_root(self, tmp_project: logic.Project) -> None:
        """`info` should contain workspace root path."""
        info = tmp_project.info
        assert "workspace_root" in info
        assert str(tmp_project.workspace_root_path) == info["workspace_root"]


class TestCreateWorkspace:
    """Tests for the `create_workspace` method."""

    def test_create_workspace(self, tmp_project: logic.Project) -> None:
        """`create_workspace` should create a Workspace instance."""
        workspace = tmp_project.create_workspace("test_workspace")

        assert isinstance(workspace, Workspace)
        assert workspace.name == "test_workspace"
        assert workspace.project == tmp_project
        assert workspace.root_path == tmp_project.workspace_root_path / "test_workspace"
        assert workspace.root_path.is_dir()

    def test_create_workspace_duplicate_raises(
        self, tmp_project: logic.Project
    ) -> None:
        """`create_workspace` should raise `FileExistsError` for duplicate name."""
        tmp_project.create_workspace("duplicate")

        with pytest.raises(FileExistsError):
            tmp_project.create_workspace("duplicate")

    def test_create_workspace_existing_directory_raises(
        self, tmp_project: logic.Project
    ) -> None:
        """`create_workspace` should raise if the directory already exists."""
        existing = tmp_project.workspace_root_path / "taken"
        existing.mkdir(parents=True)

        with pytest.raises(FileExistsError, match="already exists"):
            tmp_project.create_workspace("taken")

        # The pre-existing directory is left untouched.
        assert existing.is_dir()

    def test_create_workspace_cleans_up_read_only_dirs_on_failure(
        self,
        tmp_project: logic.Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Cleanup after a failed clone also removes read-only directories."""

        def fake_run_git(
            args: list[str],
            **kwargs: object,  # noqa: ARG001
        ) -> subprocess.CompletedProcess:
            workdir_path = pathlib.Path(args[-1])
            locked = workdir_path.parent / "locked"
            locked.mkdir()
            locked.chmod(0o500)
            message = "clone failed"
            raise RuntimeError(message)

        monkeypatch.setattr(_util, "run_git", fake_run_git)

        with pytest.raises(RuntimeError, match="clone failed"):
            tmp_project.create_workspace("doomed")

        assert not (tmp_project.workspace_root_path / "doomed").exists()

    @pytest.mark.parametrize(**INVALID_WORKSPACE_NAME_INPUTS)
    def test_invalid_name_raises(
        self,
        tmp_project: logic.Project,
        name: str,
        exception_type: type[Exception],
        message_substring: str,
    ) -> None:
        """`Workspace` with invalid name should raise ValueError."""
        with pytest.raises(exception_type, match=message_substring):
            tmp_project.create_workspace(name)

    def test_create_workspace_creates_git_repo(
        self, tmp_project: logic.Project
    ) -> None:
        """`create_workspace` should create a valid Git repository in workdir."""
        workspace = tmp_project.create_workspace("test_git_workspace")

        # Check that the `workspace.workdir_path` directory contains a .git
        # directory
        assert workspace.workdir_path.is_dir()
        assert (workspace.workdir_path / ".git").is_dir()

        # Check that git commands work in the workspace.workdir_path directory
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=workspace.workdir_path,
            capture_output=True,
            check=True,
            text=True,
        )
        assert proc.stdout.strip() == str(workspace.workdir_path)

    def test_create_workspace_adds_remote_to_original_repo(
        self, tmp_project: logic.Project
    ) -> None:
        """`create_workspace` should add workspace clone as remote in original repo."""
        workspace = tmp_project.create_workspace("test_remote_workspace")

        # Check that the remote was added to the original repository, and that
        # it points to the workspace clone with a path relative to the
        # repository root. `get-url` fails if the remote does not exist, and
        # the exact URL must be the relative path, not an absolute path that
        # merely contains it.
        remote_name = f"arborinth/{workspace.name}"
        proc = subprocess.run(
            ["git", "remote", "get-url", remote_name],
            cwd=tmp_project.repo_root_path,
            capture_output=True,
            check=True,
            text=True,
        )

        assert proc.stdout.strip() == f".arborinth/workspaces/{workspace.name}/workdir"

    def test_create_workspace_sets_relative_origin_url(
        self, tmp_project: logic.Project
    ) -> None:
        """`create_workspace` should set a relative origin URL in the clone."""
        workspace = tmp_project.create_workspace("test_relative_origin")

        proc = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=workspace.workdir_path,
            capture_output=True,
            check=True,
            text=True,
        )

        # Four levels up from the workdir is the repository root: the
        # workspace directory, the workspaces directory, `.arborinth` and the
        # repository root.
        assert proc.stdout.strip() == "../../../.."

    def test_create_workspace_fetch_works_after_repo_move(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Workspace remotes should keep working after the repo is moved."""
        repo_path = tmp_path / "repo"
        repo_path.mkdir()
        subprocess.run(["git", "init"], cwd=repo_path, check=True, capture_output=True)
        project = logic.Project(workdir=repo_path)
        workspace = project.create_workspace("test_move")

        # Run `git fetch` from a subdirectory of the clone, to verify that the
        # relative URL is resolved against the repository root and not against
        # the current directory.
        subdir_path = workspace.workdir_path / "sub"
        subdir_path.mkdir()

        moved_path = tmp_path / "moved"
        shutil.move(repo_path, moved_path)
        moved_workdir_path = moved_path / workspace.workdir_path.relative_to(repo_path)

        # The clone's `origin` is registered with a relative path.
        origin_proc = subprocess.run(
            ["git", "fetch", "origin"],
            cwd=moved_workdir_path / "sub",
            capture_output=True,
            check=False,
            text=True,
        )
        assert origin_proc.returncode == 0, origin_proc.stderr

        # The workspace remote in the original repository is registered with
        # a relative path as well.
        remote_proc = subprocess.run(
            ["git", "fetch", "arborinth/test_move"],
            cwd=moved_path,
            capture_output=True,
            check=False,
            text=True,
        )
        assert remote_proc.returncode == 0, remote_proc.stderr

    def test_create_workspace_seeds_commit_identity(
        self,
        tmp_project: logic.Project,
        tmp_path: pathlib.Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """`create_workspace` should seed the clone with the host identity."""
        git_config = tmp_path / "gitconfig"
        git_config.write_text(
            "[user]\n\tname = Test User\n\temail = test@example.com\n"
        )
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(git_config))
        monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")

        workspace = tmp_project.create_workspace("test_identity")

        proc = subprocess.run(
            ["git", "config", "--local", "--get", "user.name"],
            cwd=workspace.workdir_path,
            capture_output=True,
            check=True,
            text=True,
        )
        assert proc.stdout.strip() == "Test User"
        email_proc = subprocess.run(
            ["git", "config", "--local", "--get", "user.email"],
            cwd=workspace.workdir_path,
            capture_output=True,
            check=True,
            text=True,
        )
        assert email_proc.stdout.strip() == "test@example.com"

    def test_create_workspace_without_identity_skips_seeding(
        self,
        tmp_project: logic.Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """`create_workspace` should leave the clone unchanged without identity."""
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
        monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")

        workspace = tmp_project.create_workspace("test_no_identity")

        # No identity is configured anywhere, so the clone has no local
        # identity either
        proc = subprocess.run(
            ["git", "config", "--local", "--get", "user.name"],
            cwd=workspace.workdir_path,
            capture_output=True,
            check=False,
            text=True,
        )
        assert proc.returncode != 0

    def test_create_workspace_git_not_installed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_project: logic.Project
    ) -> None:
        """`create_workspace` should raise RuntimeError when git is not installed."""
        monkeypatch.setattr(shutil, "which", lambda _name: None)

        with pytest.raises(RuntimeError, match="Git is not installed"):
            tmp_project.create_workspace("test_no_git")

        # No directories are created when Git is missing
        assert not tmp_project.workspace_root_path.exists()

    def test_create_workspace_missing_workdir(self, tmp_git_repo: pathlib.Path) -> None:
        """`create_workspace` should report the original error for a gone workdir.

        Git availability is checked upfront, so a `FileNotFoundError` from the
        clone has another cause. The workspace directory is cleaned up.
        """
        subdir = tmp_git_repo / "subdir"
        subdir.mkdir()
        project = logic.Project(workdir=subdir)
        shutil.rmtree(subdir)

        with pytest.raises(RuntimeError, match="No such file or directory"):
            project.create_workspace("test_missing_workdir")

        # The workspace directory is cleaned up on failure
        workspace_path = project.workspace_root_path / "test_missing_workdir"
        assert not workspace_path.exists()

    def test_create_workspace_clone_failure(
        self, monkeypatch: pytest.MonkeyPatch, tmp_project: logic.Project
    ) -> None:
        """`create_workspace` should raise RuntimeError when git clone fails."""
        original_run = subprocess.run

        def mock_run(cmd: list[str], *args: object, **kwargs: object) -> None:
            # Only mock the git clone command, let other git commands pass through
            if cmd and cmd[0] == "git" and len(cmd) > 1 and cmd[1] == "clone":
                exc = subprocess.CalledProcessError(
                    128, cmd, stderr="repository not found"
                )
                raise exc
            return original_run(cmd, *args, **kwargs)

        monkeypatch.setattr(subprocess, "run", mock_run)

        with pytest.raises(RuntimeError, match="Failed to clone repository"):
            tmp_project.create_workspace("test_clone_fail")


class TestWorkspace:
    """Tests for the `workspace` method."""

    def test_workspace_retrieves_existing(self, tmp_project: logic.Project) -> None:
        """`workspace` should retrieve an existing workspace."""
        created_workspace = tmp_project.create_workspace("test_workspace")
        retrieved_workspace = tmp_project.workspace(created_workspace.name)

        assert retrieved_workspace == created_workspace

    def test_workspace_nonexistent_raises(self, tmp_project: logic.Project) -> None:
        """`workspace` should raise FileNotFoundError for non-existent workspace."""
        with pytest.raises(FileNotFoundError, match="does not exist"):
            tmp_project.workspace("nonexistent")


class TestWorkspaces:
    """Tests for the `workspaces` property."""

    def test_workspaces_empty(self, tmp_project: logic.Project) -> None:
        """Workspaces should return empty list when no workspaces exist."""
        assert tmp_project.workspaces == []

    def test_workspaces_returns_workspace_objects(
        self, tmp_project: logic.Project
    ) -> None:
        """Workspaces should return list of Workspace objects."""
        workspace_names = {"workspace1", "workspace2"}
        for name in workspace_names:
            tmp_project.create_workspace(name)

        workspaces = tmp_project.workspaces
        assert len(workspaces) == len(workspace_names)
        assert all(isinstance(ws, logic.Workspace) for ws in workspaces)
        assert {ws.name for ws in workspaces} == workspace_names

    def test_workspaces_skips_invalid_entries(self, tmp_project: logic.Project) -> None:
        """Workspaces should skip stray entries with invalid names."""
        tmp_project.create_workspace("valid")

        # A stray directory with an invalid name, and a plain file, must not
        # break the listing: constructing a `Workspace` for them would raise.
        stray = tmp_project.workspace_root_path / ".stray"
        stray.mkdir(parents=True)
        (tmp_project.workspace_root_path / "afile").touch()

        workspaces = tmp_project.workspaces
        assert [ws.name for ws in workspaces] == ["valid"]
