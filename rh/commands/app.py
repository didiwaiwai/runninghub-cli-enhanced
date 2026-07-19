"""rh app command group — custom ComfyUI AI App workflows."""
import sys
import csv
import json
import concurrent.futures
from pathlib import Path
import click
from rh import client, output


@click.group()
def app():
    """Run custom ComfyUI AI App workflows on RunningHub."""


@app.command("list")
@click.option("--search", default=None, help="Search query")
@click.option("--sort", default="RECOMMEND",
              type=click.Choice(["RECOMMEND", "HOTTEST", "NEWEST"], case_sensitive=False),
              help="Sort order")
@click.option("--page", default=1, type=int, help="Page number")
@click.option("--size", default=20, type=int, help="Results per page")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def app_list(search, sort, page, size, api_key):
    """Browse public RunningHub AI Apps."""
    try:
        result = client.list_apps(
            search=search,
            sort=sort.upper(),
            page=page,
            size=size,
            api_key=api_key,
        )
        output.print_json(result)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)


@app.command("info")
@click.argument("webapp_id")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def app_info(webapp_id, api_key):
    """Get the node schema (input fields) for an AI App."""
    try:
        result = client.get_app_info(webapp_id, api_key=api_key)
        output.print_json(result)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)


def _parse_node_arg(value):
    """Parse 'nodeId:fieldName=value' into (nodeId, fieldName, value)."""
    if ":" not in value or "=" not in value:
        raise click.BadParameter(f"Must be 'nodeId:fieldName=value', got: {value}")
    node_part, val = value.split("=", 1)
    if ":" not in node_part:
        raise click.BadParameter(f"Must be 'nodeId:fieldName=value', got: {value}")
    node_id, field_name = node_part.split(":", 1)
    return node_id.strip(), field_name.strip(), val.strip()


@app.command("run")
@click.argument("webapp_id")
@click.option("--node", "nodes", multiple=True, metavar="nodeId:fieldName=value",
              help="Set a node field value (repeatable)")
@click.option("--file", "files", multiple=True, metavar="nodeId:fieldName=/path",
              help="Upload a file to a node field (repeatable)")
@click.option("--instance", "instance_type", default="default",
              type=click.Choice(["default", "plus"], case_sensitive=False),
              help="Compute tier")
@click.option("--output", "output_path", default=None, help="Save first output file to this path")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def app_run(webapp_id, nodes, files, instance_type, output_path, api_key):
    """Execute an AI App workflow."""
    try:
        node_values = []
        for n in nodes:
            node_values.append(_parse_node_arg(n))

        file_nodes = []
        for f in files:
            file_nodes.append(_parse_node_arg(f))

        result = client.run_app(
            webapp_id=webapp_id,
            node_values=node_values,
            file_nodes=file_nodes,
            instance_type=instance_type,
            api_key=api_key,
            output_path=output_path,
        )
        output.print_json(result)
    except click.BadParameter as e:
        output.print_error("invalid_node", str(e))
        sys.exit(1)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)


@app.command("batch")
@click.argument("webapp_id")
@click.option("--input", "input_csv", required=True, type=click.Path(exists=True),
              help="CSV file: header = nodeId:fieldName columns, rows = parameter sets")
@click.option("--concurrency", default=1, type=int, help="Max parallel task submissions")
@click.option("--output-dir", "output_dir", default=None,
              help="Directory to save output files (named by row index)")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def app_batch(webapp_id, input_csv, concurrency, output_dir, api_key):
    """Run an AI App with multiple parameter sets from a CSV file."""
    try:
        rows = []
        with open(input_csv, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append(dict(row))

        if not rows:
            output.print_error("invalid_input", "CSV file has no data rows")
            sys.exit(1)

        if output_dir:
            Path(output_dir).mkdir(parents=True, exist_ok=True)

        def run_row(idx_row):
            idx, row = idx_row
            node_values = []
            file_nodes = []
            for col_key, value in row.items():
                col_key = col_key.strip()
                value = (value or "").strip()
                if not col_key or not value:
                    continue
                if ":" not in col_key:
                    continue
                node_id, field_name = col_key.split(":", 1)
                p = Path(value)
                if p.exists() and p.is_file():
                    file_nodes.append((node_id, field_name, value))
                else:
                    node_values.append((node_id, field_name, value))

            out_path = None
            if output_dir:
                out_path = str(Path(output_dir) / f"{idx}.bin")

            try:
                result = client.run_app(
                    webapp_id=webapp_id,
                    node_values=node_values,
                    file_nodes=file_nodes,
                    api_key=api_key,
                    output_path=out_path,
                )
                return {"row": idx, "status": "SUCCESS", **result}
            except client.RunningHubError as e:
                return {"row": idx, "status": "FAILED", "error": e.error_key, "message": e.message}

        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = {executor.submit(run_row, (i, row)): i for i, row in enumerate(rows)}
            for future in concurrent.futures.as_completed(futures):
                results.append(future.result())

        results.sort(key=lambda r: r["row"])
        success_count = sum(1 for r in results if r["status"] == "SUCCESS")
        output.print_json({
            "total": len(rows),
            "success": success_count,
            "failed": len(rows) - success_count,
            "results": results,
        })
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)
