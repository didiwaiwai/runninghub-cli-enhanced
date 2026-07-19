"""rh account command group."""
import sys
import click
from rh import client, output


@click.group()
def account():
    """Account balance and status."""


@account.command("status")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def status(api_key):
    """Check account balance and active task count."""
    try:
        data = client.get_account_status(api_key=api_key)
        output.print_json(data)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)
