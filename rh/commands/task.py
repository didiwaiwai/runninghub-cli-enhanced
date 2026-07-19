"""rh task command group."""
import sys
import click
from rh import client, output


@click.group()
def task():
    """Check task status and retrieve outputs."""


@task.command("status")
@click.argument("task_id")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def task_status(task_id, api_key):
    """Check the status of a running or completed task."""
    try:
        data = client.get_task_status(task_id, api_key=api_key)
        output.print_json(data)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)


@task.command("outputs")
@click.argument("task_id")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
@click.option("--output", "output_path", default=None, help="Save first output file to this path")
def task_outputs(task_id, api_key, output_path):
    """Fetch outputs for a completed task."""
    try:
        data = client.get_task_status(task_id, api_key=api_key)
        saved_to = None
        if output_path and data.get("outputs"):
            file_url = data["outputs"][0].get("fileUrl") or data["outputs"][0].get("download_url", "")
            if file_url:
                saved_to = client._download_file(file_url, output_path)
        data["savedTo"] = saved_to
        output.print_json(data)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)
