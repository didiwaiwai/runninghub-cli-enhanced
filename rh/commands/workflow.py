"""rh workflow command group — workspace workflow execution."""
import sys
import click
from rh import client, output


@click.group()
def workflow():
    """Run workspace workflows on RunningHub."""


@workflow.command("run")
@click.argument("workflow_id")
@click.option("--node", "nodes", multiple=True, metavar="nodeId:fieldName=value",
              help="Set a node field value (repeatable)")
@click.option("--file", "files", multiple=True, metavar="nodeId:fieldName=/path",
              help="Upload a file to a node field (repeatable)")
@click.option("--output", "-o", "output_path", default=None,
              help="Output file path (name.png) or directory (dir/). Default: ~/rh-output/")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def workflow_run(workflow_id, nodes, files, output_path, api_key):
    """Execute a workspace workflow.

    \b
    Output examples:
      -o cat.png        Save all files, auto _1,_2 suffix for extras
      -o ./results/     Save all files into results/ with original names
      (no -o)           Default to %USERPROFILE%\\rh-output\\
    """
    try:
        node_values = []
        for n in nodes:
            if ":" not in n or "=" not in n:
                raise click.BadParameter(f"Must be 'nodeId:fieldName=value', got: {n}")
            node_part, val = n.split("=", 1)
            node_id, field_name = node_part.split(":", 1)
            node_values.append((node_id.strip(), field_name.strip(), val.strip()))

        file_nodes = []
        for f in files:
            if ":" not in f or "=" not in f:
                raise click.BadParameter(f"Must be 'nodeId:fieldName=/path', got: {f}")
            node_part, val = f.split("=", 1)
            node_id, field_name = node_part.split(":", 1)
            file_nodes.append((node_id.strip(), field_name.strip(), val.strip()))

        result = client.run_workflow(
            workflow_id=workflow_id,
            node_values=node_values,
            file_nodes=file_nodes,
            api_key=api_key,
            output=output_path,
        )
        output.print_json(result)
    except click.BadParameter as e:
        output.print_error("invalid_node", str(e))
        sys.exit(1)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)
