"""Main Click entry point for the `rh` CLI."""
import click
from rh.commands.account import account
from rh.commands.model import model
from rh.commands.app import app
from rh.commands.task import task
from rh.commands.workflow import workflow


@click.group()
@click.version_option(package_name="runninghub-cli")
def cli():
    """rh — agent-native CLI for RunningHub AI platform.

    \b
    Quick start:
      export RH_API_KEY=your_api_key
      rh account status
      rh model auto --task text-to-image --prompt "a sunset" --output out.png
      rh app list --search "anime"

    \b
    Command groups:
      rh model     Built-in AI models (209 endpoints: image/video/audio/3D)
      rh app       Custom ComfyUI AI App workflows
      rh workflow  Workspace workflow execution
      rh task      Check task status and retrieve outputs
      rh account   Account balance and status
    """


cli.add_command(account)
cli.add_command(model)
cli.add_command(app)
cli.add_command(task)
cli.add_command(workflow)


def main():
    cli()


if __name__ == "__main__":
    main()
