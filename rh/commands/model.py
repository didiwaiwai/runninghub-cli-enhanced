"""rh model command group — standard 209-endpoint API."""
import sys
import click
from rh import client, output, catalog as catalog_module


@click.group()
def model():
    """Generate content using RunningHub's 209 built-in AI models."""


@model.command("list")
@click.option("--type", "type_filter", default=None,
              help="Filter by output type: image, video, audio, 3d, text")
@click.option("--task", "task_filter", default=None,
              help="Filter by task (e.g. text-to-image, image-to-video)")
@click.option("--top", "top", default=None, type=int,
              help="Return only the top N endpoints by popularity")
def model_list(type_filter, task_filter, top):
    """List available model endpoints from the built-in catalog."""
    try:
        cat = catalog_module.load_catalog()
        results = client.list_models(
            type_filter=type_filter,
            task_filter=task_filter,
            top=top,
            catalog=cat,
        )
        output.print_json(results)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)


@model.command("info")
@click.argument("endpoint")
def model_info(endpoint):
    """Show parameter schema for a model endpoint."""
    try:
        cat = catalog_module.load_catalog()
        result = client.get_model_info(endpoint, cat)
        output.print_json(result)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)


@model.command("run")
@click.argument("endpoint")
@click.option("--prompt", default=None, help="Text prompt")
@click.option("--image", default=None, help="Input image file path")
@click.option("--video", default=None, help="Input video file path")
@click.option("--audio", default=None, help="Input audio file path")
@click.option("--param", "params", multiple=True, metavar="KEY=VALUE",
              help="Additional parameters (repeatable, e.g. --param style=anime)")
@click.option("--output", "output_path", default=None, help="Save result file to this path")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def model_run(endpoint, prompt, image, video, audio, params, output_path, api_key):
    """Execute a model endpoint and wait for the result."""
    try:
        cat = catalog_module.load_catalog()
        params_dict = {}
        if prompt:
            params_dict["prompt"] = prompt
        if image:
            params_dict["image"] = image
        if video:
            params_dict["video"] = video
        if audio:
            params_dict["audio"] = audio
        for p in params:
            if "=" not in p:
                output.print_error("invalid_param", f"Parameter must be KEY=VALUE, got: {p}")
                sys.exit(1)
            k, v = p.split("=", 1)
            params_dict[k.strip()] = v.strip()

        result = client.run_model(
            endpoint=endpoint,
            params_dict=params_dict,
            api_key=api_key,
            output_path=output_path,
            catalog=cat,
        )
        output.print_json(result)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)


@model.command("auto")
@click.option("--task", "task_name", required=True,
              help="Task type (e.g. text-to-image, image-to-video, text-to-speech)")
@click.option("--prompt", default=None, help="Text prompt")
@click.option("--image", default=None, help="Input image file path")
@click.option("--video", default=None, help="Input video file path")
@click.option("--audio", default=None, help="Input audio file path")
@click.option("--param", "params", multiple=True, metavar="KEY=VALUE",
              help="Additional parameters (repeatable)")
@click.option("--output", "output_path", default=None, help="Save result file to this path")
@click.option("--api-key", envvar="RH_API_KEY", default=None, help="RunningHub API key")
def model_auto(task_name, prompt, image, video, audio, params, output_path, api_key):
    """Auto-select the best model for a task and run it."""
    try:
        cat = catalog_module.load_catalog()
        candidates = client.list_models(task_filter=task_name, catalog=cat, top=1)
        if not candidates:
            output.print_error("invalid_endpoint", f"No endpoints found for task '{task_name}'")
            sys.exit(1)
        selected = candidates[0]["endpoint"]

        params_dict = {}
        if prompt:
            params_dict["prompt"] = prompt
        if image:
            params_dict["image"] = image
        if video:
            params_dict["video"] = video
        if audio:
            params_dict["audio"] = audio
        for p in params:
            if "=" not in p:
                output.print_error("invalid_param", f"Parameter must be KEY=VALUE, got: {p}")
                sys.exit(1)
            k, v = p.split("=", 1)
            params_dict[k.strip()] = v.strip()

        result = client.run_model(
            endpoint=selected,
            params_dict=params_dict,
            api_key=api_key,
            output_path=output_path,
            catalog=cat,
        )
        result["selectedEndpoint"] = selected
        output.print_json(result)
    except client.RunningHubError as e:
        output.print_error(e.error_key, e.message)
        sys.exit(1)
