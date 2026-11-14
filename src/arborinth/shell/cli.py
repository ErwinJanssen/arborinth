"""CLI for Arborinth's `shell` module.

This module provides the command-line interface for shell-related operations.
"""

import sys
import typing

import click

from arborinth.shell import JailBackend, MountSpec

if typing.TYPE_CHECKING:
    from arborinth import Project


class MountSpecParamType(click.ParamType):
    """Click parameter type for converting mount spec strings to MountSpec objects."""

    name = "mountspec"

    def convert(
        self,
        value: str,
        param: click.Parameter | None,  # noqa: ARG002
        ctx: click.Context | None,  # noqa: ARG002
    ) -> MountSpec:
        """Convert a mount spec string to a MountSpec object."""
        try:
            return MountSpec.from_spec(value)
        except ValueError as exc:
            self.fail(str(exc))


@click.command()
@click.argument("workspace_name")
@click.argument("args", nargs=-1, required=False)
@click.option(
    "--jail",
    type=click.Choice(
        [jail.name.lower() for jail in JailBackend], case_sensitive=False
    ),
    callback=lambda ctx, param, value: JailBackend[value.upper()],  # noqa: ARG005
    default=JailBackend.NONE.name.lower(),
    show_default=True,
    help="Jail backend to use for isolation.",
)
@click.option(
    "--mount",
    type=MountSpecParamType(),
    multiple=True,
    help=(
        "Mount specification (e.g. ro:/src:/dest, tmpfs:/tmp)."
        " Can be specified multiple times."
    ),
)
@click.option(
    "--env",
    "env_vars",
    multiple=True,
    metavar="KEY=VALUE",
    help=(
        "Set an environment variable for the command, merged over the current"
        " environment. Can be specified multiple times."
    ),
)
@click.pass_context
def shell(  # noqa: PLR0913, PLR0917
    ctx: click.Context,
    workspace_name: str,
    args: tuple[str, ...],
    jail: JailBackend,
    mount: tuple[MountSpec, ...],
    env_vars: tuple[str, ...],
) -> None:
    """Run a shell or command in a workspace.

    Opens an interactive shell session or executes a command in the specified
    workspace. The workspace must already exist in the project.

    If no command is specified (i.e., only the workspace name is provided),
    opens a shell session in the workspace's workdir using the default shell
    (from `$SHELL`, falling back to bash or sh).

    If a command is provided, executes that command in the workspace's workdir
    instead of opening a shell. The exit code of the command is propagated.

    Use --jail to select the isolation backend. Available backends:
    -   none (no isolation, run directly in the host)
    -   bubblewrap (bubblewrap sandbox)
    """
    project: Project = ctx.obj

    try:
        workspace = project.workspace(workspace_name)
    except (FileNotFoundError, ValueError) as exc:
        message = str(exc)
        raise click.ClickException(message) from exc

    env: dict[str, str] = {}
    for item in env_vars:
        key, sep, value = item.partition("=")
        if not sep or not key:
            message = f"Invalid --env value (expected KEY=VALUE): {item}"
            raise click.BadParameter(message)
        env[key] = value

    try:
        proc = workspace.shell(
            args=args or None, jail_backend=jail, mount_specs=mount, env=env or None
        )
    except FileNotFoundError as exc:
        message = str(exc)
        raise click.ClickException(message) from exc

    # Propagate the exit code of the shell process.
    sys.exit(proc.returncode)
