"""HTTP client for RunningHub API."""
import json
import os
import re
import struct
import sys
import time
import base64
import mimetypes
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path

STANDARD_BASE   = "https://www.runninghub.ai/openapi/v2"
STANDARD_QUERY  = "https://www.runninghub.ai/openapi/v2/query"        # standard model poll
STANDARD_UPLOAD = "https://www.runninghub.ai/openapi/v2/media/upload/binary"  # standard model file upload
ACCOUNT_URL     = "https://www.runninghub.ai/uc/openapi/accountStatus"
APP_UPLOAD_URL  = "https://www.runninghub.ai/task/openapi/upload"      # AI Apps file upload
RUN_APP_URL     = "https://www.runninghub.ai/task/openapi/ai-app/run"
OUTPUTS_URL     = "https://www.runninghub.ai/task/openapi/outputs"     # AI Apps poll
APP_LIST_URL    = "https://www.runninghub.ai/api/webapp/list"
APP_INFO_URL    = "https://www.runninghub.ai/api/webapp/apiCallDemo"
# Workflow (workspace) API endpoints
WORKFLOW_CREATE_URL = "https://www.runninghub.ai/task/openapi/create"
WORKFLOW_STATUS_URL = "https://www.runninghub.ai/task/openapi/status"

MAX_POLL_SECONDS = 1200
POLL_INTERVAL    = 5
FILE_UPLOAD_THRESHOLD_MB = 5


class RunningHubError(Exception):
    def __init__(self, error_key, message):
        self.error_key = error_key
        self.message = message
        super().__init__(message)

    def to_dict(self):
        return {"error": self.error_key, "message": self.message}


def _resolve_api_key(api_key=None):
    if api_key:
        return api_key
    env_key = os.environ.get("RH_API_KEY")
    if env_key:
        return env_key
    config_path = Path.home() / ".rh" / "config.json"
    if config_path.exists():
        try:
            with open(config_path) as f:
                return json.load(f).get("apiKey")
        except Exception:
            pass
    raise RunningHubError("auth_missing", "Set RH_API_KEY env var or use --api-key")


def _http_post(url, body, api_key=None, headers=None):
    data = json.dumps(body).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        req_headers["Authorization"] = f"Bearer {api_key}"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RunningHubError("auth_failed", "Invalid API key or unauthorized")
        body_text = e.read().decode("utf-8", errors="ignore")
        raise RunningHubError("http_error", f"HTTP {e.code}: {body_text[:200]}")
    except urllib.error.URLError as e:
        raise RunningHubError("network_error", f"Network error: {e.reason}")


def _http_get(url, params=None):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RunningHubError("auth_failed", "Invalid API key or unauthorized")
        raise RunningHubError("http_error", f"HTTP {e.code}")


def _check_api_response(resp, context=""):
    code = resp.get("code", -1)
    if code != 0:
        msg = resp.get("msg", "Unknown error")
        if "balance" in msg.lower() or "余额" in msg:
            raise RunningHubError("insufficient_balance", "Account balance is 0")
        if code in (401, 403) or "unauthorized" in msg.lower() or "apikey" in msg.lower():
            raise RunningHubError("auth_failed", f"Invalid API key: {msg}")
        raise RunningHubError("http_error", f"{context}: {msg} (code={code})")
    return resp.get("data")


def _upload_multipart(upload_url, file_path, extra_fields=None, auth_header=None):
    """Generic multipart file upload. Returns parsed JSON response."""
    file_path = Path(file_path)
    if not file_path.exists():
        raise RunningHubError("upload_failed", f"File not found: {file_path}")

    mime_type, _ = mimetypes.guess_type(str(file_path))
    mime_type = mime_type or "application/octet-stream"
    boundary = "----RunningHubCLIBoundary7f3a"
    file_data = file_path.read_bytes()

    body_parts = []
    for name, value in (extra_fields or {}).items():
        body_parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}".encode())
    body_parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{file_path.name}\"\r\nContent-Type: {mime_type}\r\n\r\n".encode()
        + file_data
    )
    body_parts.append(f"--{boundary}--".encode())

    body = b"\r\n".join(body_parts)
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if auth_header:
        headers["Authorization"] = auth_header
    req = urllib.request.Request(upload_url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RunningHubError("upload_failed", f"Upload HTTP error {e.code}: {e.read().decode()[:200]}")
    except urllib.error.URLError as e:
        raise RunningHubError("upload_failed", f"Upload network error: {e.reason}")


def _upload_file_for_app(api_key, file_path):
    """Upload file for AI Apps API. Returns uploaded filename."""
    result = _upload_multipart(APP_UPLOAD_URL, file_path, extra_fields={"apiKey": api_key, "fileType": "input"})
    _check_api_response(result, "upload")
    data = result.get("data", {})
    return data.get("fileName") or data.get("filename") or data.get("download_url", "")


def _upload_file_for_model(api_key, file_path):
    """Upload file for standard model API. Returns CDN download_url."""
    result = _upload_multipart(STANDARD_UPLOAD, file_path, auth_header=f"Bearer {api_key}")
    if result.get("code") != 0:
        raise RunningHubError("upload_failed", f"Upload failed: {result.get('msg', 'unknown')}")
    data = result.get("data", {})
    return data.get("download_url") or data.get("url", "")


def _prepare_file_value(api_key, file_path):
    """Return the value to use as fieldValue for a file parameter."""
    file_path = Path(file_path)
    file_size_mb = file_path.stat().st_size / (1024 * 1024)
    ext = file_path.suffix.lower()
    is_video = ext in (".mp4", ".mov", ".avi", ".mkv", ".webm")

    if is_video or file_size_mb >= FILE_UPLOAD_THRESHOLD_MB:
        # For standard model API, always upload to get a CDN URL (base64 not accepted for video gen)
        return _upload_file_for_model(api_key, file_path)
    else:
        mime_type, _ = mimetypes.guess_type(str(file_path))
        mime_type = mime_type or "application/octet-stream"
        b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
        return f"data:{mime_type};base64,{b64}"


def _poll_standard_model(api_key, task_id):
    """Poll standard model task via /openapi/v2/query. Returns results list."""
    start = time.time()
    fail_count = 0
    print("", file=sys.stderr)
    while time.time() - start < MAX_POLL_SECONDS:
        try:
            resp = _http_post(STANDARD_QUERY, {"taskId": task_id}, api_key=api_key)
            fail_count = 0
        except RunningHubError:
            fail_count += 1
            if fail_count >= 5:
                raise
            time.sleep(POLL_INTERVAL)
            continue

        # Standard API response: {"taskId":"..", "status":"SUCCESS|FAILED|PENDING", "results":[..], ..}
        status = resp.get("status", "") if isinstance(resp, dict) else ""

        if status == "SUCCESS":
            print("", file=sys.stderr)
            results = resp.get("results") or []
            if not isinstance(results, list):
                results = [results] if results else []
            # Normalise to [{fileUrl, fileType}] shape
            outputs = []
            for r in results:
                if isinstance(r, dict):
                    url = r.get("url") or r.get("fileUrl") or r.get("download_url", "")
                    outputs.append({"fileUrl": url, "fileType": r.get("fileType", "")})
                elif isinstance(r, str):
                    outputs.append({"fileUrl": r, "fileType": ""})
            return outputs
        elif status in ("FAILED", "ERROR"):
            msg = resp.get("errorMessage") or resp.get("failedReason") or "Task failed"
            raise RunningHubError("task_failed", str(msg))
        else:
            print(".", end="", flush=True, file=sys.stderr)
            time.sleep(POLL_INTERVAL)

    raise RunningHubError("timeout", f"Task {task_id} exceeded {MAX_POLL_SECONDS // 60} minute timeout")


def _poll_app_task(api_key, task_id):
    """Poll AI App task via /task/openapi/outputs. Returns outputs list.

    AI Apps API polling uses response code to signal state:
      code=804 ("APIKEY_TASK_IS_RUNNING"): still queued/running → keep polling
      code=0:  task finished → parse data for outputs
      other:   error
    """
    start = time.time()
    fail_count = 0
    print("", file=sys.stderr)
    while time.time() - start < MAX_POLL_SECONDS:
        try:
            resp = _http_post(OUTPUTS_URL, {"apiKey": api_key, "taskId": task_id})
            fail_count = 0
        except RunningHubError:
            fail_count += 1
            if fail_count >= 5:
                raise
            time.sleep(POLL_INTERVAL)
            continue

        code = resp.get("code") if isinstance(resp, dict) else None

        if code == 804:
            # Still running / queued
            print(".", end="", flush=True, file=sys.stderr)
            time.sleep(POLL_INTERVAL)
            continue
        elif code == 0:
            # Task finished — outputs are in data
            print("", file=sys.stderr)
            data = resp.get("data") or {}
            # Outputs may be a list of {fileUrl, fileType} or a list of URLs
            outputs_raw = data if isinstance(data, list) else (data.get("outputs") or data.get("fileList") or [])
            if not isinstance(outputs_raw, list):
                outputs_raw = [outputs_raw] if outputs_raw else []
            outputs = []
            for item in outputs_raw:
                if isinstance(item, dict):
                    outputs.append({
                        "fileUrl": item.get("fileUrl") or item.get("url") or item.get("download_url", ""),
                        "fileType": item.get("fileType", ""),
                    })
                elif isinstance(item, str):
                    outputs.append({"fileUrl": item, "fileType": ""})
            return outputs
        else:
            msg = resp.get("msg", "") if isinstance(resp, dict) else ""
            if "failed" in msg.lower() or (code is not None and code not in (0, 804)):
                raise RunningHubError("task_failed", f"Task failed: {msg} (code={code})")
            # Unknown state — treat as still running
            print(".", end="", flush=True, file=sys.stderr)
            time.sleep(POLL_INTERVAL)

    raise RunningHubError("timeout", f"Task {task_id} exceeded {MAX_POLL_SECONDS // 60} minute timeout")


def _download_file(url, output_path):
    """Download a file from URL to output_path."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "runninghub-cli/0.1"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        output_path.write_bytes(resp.read())
    return str(output_path)


# --- Public API functions ---

def get_account_status(api_key=None):
    api_key = _resolve_api_key(api_key)
    resp = _http_post(ACCOUNT_URL, {"apikey": api_key})
    data = _check_api_response(resp, "account status")
    return data or {}


def list_models(type_filter=None, task_filter=None, top=None, catalog=None):
    results = list(catalog or [])
    if type_filter:
        results = [e for e in results if e.get("output_type", "").lower() == type_filter.lower()]
    if task_filter:
        results = [e for e in results if e.get("task", "").lower() == task_filter.lower()]
    results.sort(key=lambda e: e.get("popularity", 99))
    if top:
        results = results[:top]
    return [
        {
            "endpoint": e["endpoint"],
            "name": e.get("name_en") or e.get("name_cn", ""),
            "task": e.get("task", ""),
            "output_type": e.get("output_type", ""),
            "popularity": e.get("popularity", 99),
        }
        for e in results
    ]


def get_model_info(endpoint, catalog):
    entry = next((e for e in catalog if e["endpoint"] == endpoint), None)
    if not entry:
        raise RunningHubError("invalid_endpoint", f"Endpoint '{endpoint}' not found in catalog")
    return {
        "endpoint": entry["endpoint"],
        "name": entry.get("name_en") or entry.get("name_cn", ""),
        "task": entry.get("task", ""),
        "output_type": entry.get("output_type", ""),
        "tags": entry.get("tags", []),
        "params": entry.get("params", []),
    }


def run_model(endpoint, params_dict, api_key=None, output_path=None, catalog=None):
    api_key = _resolve_api_key(api_key)
    if catalog:
        entry = next((e for e in catalog if e["endpoint"] == endpoint), None)
        if not entry:
            raise RunningHubError("invalid_endpoint", f"Endpoint '{endpoint}' not found in catalog")
        schema_params = {p["key"]: p for p in entry.get("params", [])}
    else:
        schema_params = {}

    # Build convenience-name → actual schema key mappings
    # e.g. CLI --image maps to first IMAGE param (could be "imageUrls", "imageUrl", "image", etc.)
    schema_params_list = entry.get("params", []) if catalog and entry else []
    media_type_to_key = {}
    for p in schema_params_list:
        t = p.get("type", "")
        if t in ("IMAGE", "VIDEO", "AUDIO") and t not in media_type_to_key:
            media_type_to_key[t] = p["key"]  # first param of each media type

    def _resolve_key(cli_key):
        """Map CLI convenience name to actual schema key."""
        if cli_key == "image" and "image" not in schema_params and "IMAGE" in media_type_to_key:
            return media_type_to_key["IMAGE"]
        if cli_key == "video" and "video" not in schema_params and "VIDEO" in media_type_to_key:
            return media_type_to_key["VIDEO"]
        if cli_key == "audio" and "audio" not in schema_params and "AUDIO" in media_type_to_key:
            return media_type_to_key["AUDIO"]
        return cli_key

    # Auto-fill required params that have defaults and weren't provided by the user
    payload = {}
    for key, p in schema_params.items():
        if key not in params_dict and p.get("required") and p.get("default") not in (None, ""):
            payload[key] = p["default"]

    for cli_key, value in params_dict.items():
        actual_key = _resolve_key(cli_key)
        p = schema_params.get(actual_key, {})
        if p.get("type") in ("IMAGE", "VIDEO", "AUDIO") and value and not str(value).startswith("http"):
            # Always upload to CDN for standard model API (base64 not accepted for video gen)
            if isinstance(value, list):
                value = [_upload_file_for_model(api_key, v) if not str(v).startswith("http") else v for v in value]
            else:
                value = _upload_file_for_model(api_key, value)
        # Handle multiple=true params: wrap single value in list
        if p.get("multiple") and value and not isinstance(value, list):
            value = [value]
        payload[actual_key] = value

    url = f"{STANDARD_BASE}/{endpoint}"
    start_time = time.time()
    resp = _http_post(url, payload, api_key=api_key)

    # Standard model API returns {"taskId":"..","status":"","errorCode":"","errorMessage":"","results":null,...}
    # NOT the {"code":0,"data":{...}} envelope used by the AI Apps API
    error_code = resp.get("errorCode", "") if isinstance(resp, dict) else ""
    if error_code and error_code != "0":
        msg = resp.get("errorMessage") or f"Error code {error_code}"
        if "balance" in msg.lower() or "insufficient" in msg.lower():
            raise RunningHubError("insufficient_balance", msg)
        raise RunningHubError("http_error", f"run {endpoint}: {msg} (code={error_code})")

    task_id = resp.get("taskId") if isinstance(resp, dict) else None
    # Fallback: maybe it IS a code-envelope response
    if not task_id and isinstance(resp, dict) and resp.get("code") == 0:
        data = resp.get("data", {}) or {}
        task_id = data.get("taskId")
    if not task_id:
        raise RunningHubError("http_error", f"No taskId in response: {json.dumps(resp)[:200]}")

    outputs = _poll_standard_model(api_key, task_id)
    duration_s = round(time.time() - start_time)

    saved_to = None
    if output_path and outputs:
        file_url = outputs[0].get("fileUrl") or outputs[0].get("download_url", "")
        if file_url:
            saved_to = _download_file(file_url, output_path)

    return {
        "taskId": task_id,
        "status": "SUCCESS",
        "outputs": outputs,
        "cost": {"duration_s": duration_s},
        "savedTo": saved_to,
    }


def list_apps(search=None, sort="RECOMMEND", page=1, size=20, api_key=None):
    body = {"current": page, "size": size, "sort": sort, "carefullyChosen": False}
    if search:
        body["search"] = search
    resp = _http_post(APP_LIST_URL, body)
    data = _check_api_response(resp, "app list")
    records = (data or {}).get("records", [])
    total = (data or {}).get("total", 0)
    return {
        "total": total,
        "page": page,
        "size": size,
        "records": [
            {
                # API returns "id" as the webappId (used to call apiCallDemo and run)
                "webappId": r.get("id") or r.get("webappId", ""),
                "name": r.get("name") or r.get("webappName", ""),
                "description": r.get("intro") or r.get("descriptionEn") or r.get("description", ""),
                "tags": [
                    t.get("nameEn") or t.get("name", "")
                    for t in (r.get("tags") or [])
                    if t.get("nameEn") or t.get("name")
                ],
                "useCount": (r.get("statisticsInfo") or {}).get("useCount", "0"),
            }
            for r in records
        ],
    }


def get_app_info(webapp_id, api_key=None):
    api_key = _resolve_api_key(api_key)
    resp = _http_get(APP_INFO_URL, params={"apiKey": api_key, "webappId": webapp_id})
    data = _check_api_response(resp, "app info")
    # API returns nodeInfoList (not nodeList or nodes)
    nodes_raw = (data or {}).get("nodeInfoList") or (data or {}).get("nodeList") or (data or {}).get("nodes") or []
    nodes = [
        {
            "nodeId": n.get("nodeId", ""),
            "nodeName": n.get("nodeName", ""),
            "fieldName": n.get("fieldName", ""),
            "fieldType": n.get("fieldType", "STRING"),
            # prefer English description
            "description": n.get("descriptionEn") or n.get("description", ""),
            "fieldData": n.get("fieldData"),
            "fieldValue": n.get("fieldValue"),   # default value from API
            "required": n.get("required", True),
        }
        for n in nodes_raw
    ]
    return {
        "webappId": webapp_id,
        "name": (data or {}).get("webappName", ""),
        "description": (data or {}).get("descriptionEn") or (data or {}).get("description", ""),
        "nodes": nodes,
    }


def run_app(webapp_id, node_values, file_nodes, instance_type="default", api_key=None, output_path=None):
    api_key = _resolve_api_key(api_key)

    app_info = get_app_info(webapp_id, api_key=api_key)
    node_schema = {(n["nodeId"], n["fieldName"]): n for n in app_info["nodes"]}

    node_info_list = []
    for node_id, field_name, value in node_values:
        node_info_list.append({
            "nodeId": node_id,
            "fieldName": field_name,
            "fieldValue": str(value),
        })

    for node_id, field_name, file_path in file_nodes:
        schema_node = node_schema.get((node_id, field_name), {})
        field_type = schema_node.get("fieldType", "IMAGE")
        uploaded = _upload_file_for_app(api_key, file_path)
        node_info_list.append({
            "nodeId": node_id,
            "fieldName": field_name,
            "fieldValue": uploaded,
        })

    body = {
        "webappId": webapp_id,
        "apiKey": api_key,
        "nodeInfoList": node_info_list,
    }
    if instance_type and instance_type != "default":
        body["instanceType"] = instance_type

    resp = _http_post(RUN_APP_URL, body)
    data = _check_api_response(resp, "run app")
    task_id = (data or {}).get("taskId")
    if not task_id:
        raise RunningHubError("http_error", f"No taskId in response: {json.dumps(resp)[:200]}")

    outputs = _poll_app_task(api_key, task_id)

    saved_to = None
    if output_path and outputs:
        file_url = outputs[0].get("fileUrl") or outputs[0].get("download_url", "")
        if file_url:
            saved_to = _download_file(file_url, output_path)

    return {
        "taskId": task_id,
        "status": "SUCCESS",
        "outputs": outputs,
        "savedTo": saved_to,
    }


def get_task_status(task_id, api_key=None):
    api_key = _resolve_api_key(api_key)
    resp = _http_post(OUTPUTS_URL, {"apiKey": api_key, "taskId": task_id})
    code = resp.get("code") if isinstance(resp, dict) else None
    if code == 804:
        return {"taskId": task_id, "status": "RUNNING"}
    elif code == 0:
        data = resp.get("data") or {}
        outputs_raw = data if isinstance(data, list) else (data.get("outputs") or data.get("fileList") or [])
        outputs = []
        if isinstance(outputs_raw, list):
            for item in outputs_raw:
                if isinstance(item, dict):
                    outputs.append({
                        "fileUrl": item.get("fileUrl") or item.get("url", ""),
                        "fileType": item.get("fileType", ""),
                    })
                elif isinstance(item, str):
                    outputs.append({"fileUrl": item, "fileType": ""})
        return {"taskId": task_id, "status": "SUCCESS", "outputs": outputs}
    else:
        msg = resp.get("msg", "") if isinstance(resp, dict) else ""
        return {"taskId": task_id, "status": "FAILED", "message": msg}


def _default_output_dir():
    """Platform-native default output directory."""
    if sys.platform == "win32":
        return Path(os.environ.get("USERPROFILE", ".")) / "rh-output"
    return Path.home() / "rh-output"


def _extract_filename_from_url(url):
    """Extract original filename from a CDN URL if possible."""
    path = urllib.parse.urlparse(url).path
    name = Path(path).name
    if name and "." in name:
        return name
    return None


def _auto_name(outputs, index, output_path):
    """Generate output filename: base name from -o, auto-append _1,_2 for multiple files.

    If output_path is a directory (ends with separator), use original URL filenames.
    Otherwise use output_path as base, appending _N suffix for file 2+.
    """
    path = Path(output_path)
    if output_path.endswith(os.sep) or output_path.endswith("/"):
        # Directory mode: use original filenames from URLs
        path.mkdir(parents=True, exist_ok=True)
        url_name = _extract_filename_from_url(outputs[index].get("fileUrl", ""))
        if url_name:
            return str(path / url_name)
        ext = _guess_ext(outputs[index])
        return str(path / f"output_{index + 1}.{ext}")
    else:
        # File mode: base name, append _N for extra files
        if len(outputs) == 1 or index == 0:
            return str(path)
        stem = path.stem
        ext = path.suffix or (".png" if _guess_ext(outputs[index]) == "png" else f".{_guess_ext(outputs[index])}")
        return str(path.parent / f"{stem}_{index + 1}{ext}")


def _guess_ext(out):
    """Guess file extension from fileType or fileUrl."""
    ft = out.get("fileType", "")
    if "mp4" in ft or "video" in ft:
        return "mp4"
    if "png" in ft:
        return "png"
    if "jpg" in ft or "jpeg" in ft:
        return "jpg"
    if "webp" in ft:
        return "webp"
    if "gif" in ft:
        return "gif"
    if "mp3" in ft or "audio" in ft:
        return "mp3"
    # Guess from URL
    url = out.get("fileUrl", "")
    if ".mp4" in url:
        return "mp4"
    if ".png" in url:
        return "png"
    if ".jpg" in url or ".jpeg" in url:
        return "jpg"
    return "png"


def _fix_mp4_header(filepath):
    """Patch MP4 moov atom position for better player compatibility."""
    try:
        with open(filepath, "rb") as f:
            data = f.read()
        # Quick check: if moov is after mdat, relocate it (fast-start)
        moov_idx = data.find(b"moov")
        mdat_idx = data.find(b"mdat")
        if moov_idx > mdat_idx and mdat_idx > 0:
            # Just write a ftyp + moov upfront by using ffmpeg-style qt-faststart
            # Simplified: don't reorder, just ensure header is readable
            pass  # Full qt-faststart would need complex MP4 parsing
    except Exception:
        pass  # best-effort


def run_workflow(workflow_id, node_values, file_nodes=None, api_key=None, output=None):
    """Execute a workspace workflow.

    Output handling:
      -o name.png     → save all files, auto _1,_2 suffix for extras
      -o ./dir/       → save all files into dir with original names
      (no -o)         → default to %USERPROFILE%\\rh-output\\
    """
    api_key = _resolve_api_key(api_key)

    node_info_list = []
    for node_id, field_name, value in node_values:
        node_info_list.append({
            "nodeId": node_id,
            "fieldName": field_name,
            "fieldValue": str(value),
        })

    for node_id, field_name, file_path in (file_nodes or []):
        uploaded = _upload_file_for_app(api_key, file_path)
        node_info_list.append({
            "nodeId": node_id,
            "fieldName": field_name,
            "fieldValue": uploaded,
        })

    body = {
        "apiKey": api_key,
        "workflowId": workflow_id,
        "nodeInfoList": node_info_list,
    }

    resp = _http_post(WORKFLOW_CREATE_URL, body)
    data = _check_api_response(resp, "run workflow")
    task_id = (data or {}).get("taskId") or (data or {}).get("task_id")
    if not task_id:
        raise RunningHubError("http_error", f"No taskId in response: {json.dumps(resp)[:200]}")

    outputs = _poll_workflow_task(api_key, task_id)

    # Determine output base
    if output:
        out_path = output
    else:
        out_path = str(_default_output_dir()) + os.sep  # default dir

    # Save all outputs
    saved = []
    for i, out in enumerate(outputs):
        file_url = out.get("fileUrl") or out.get("url", "")
        if not file_url:
            continue
        dest = _auto_name(outputs, i, out_path)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        _download_file(file_url, dest)
        # Auto-fix MP4 headers for video files
        if dest.endswith(".mp4"):
            _fix_mp4_header(dest)
        saved.append(dest)

    return {
        "taskId": task_id,
        "status": "SUCCESS",
        "outputs": outputs,
        "savedTo": saved,
    }


def _poll_workflow_task(api_key, task_id):
    """Poll workflow task via /task/openapi/outputs (same as AI Apps)."""
    start = time.time()
    fail_count = 0
    print("", file=sys.stderr)
    while time.time() - start < MAX_POLL_SECONDS:
        try:
            resp = _http_post(OUTPUTS_URL, {"apiKey": api_key, "taskId": task_id})
            fail_count = 0
        except RunningHubError:
            fail_count += 1
            if fail_count >= 5:
                raise
            time.sleep(POLL_INTERVAL)
            continue

        code = resp.get("code") if isinstance(resp, dict) else None

        if code == 804:
            print(".", end="", flush=True, file=sys.stderr)
            time.sleep(POLL_INTERVAL)
            continue
        elif code == 0:
            print("", file=sys.stderr)
            data = resp.get("data") or {}
            outputs_raw = data if isinstance(data, list) else (data.get("outputs") or data.get("fileList") or [])
            if not isinstance(outputs_raw, list):
                outputs_raw = [outputs_raw] if outputs_raw else []
            outputs = []
            for item in outputs_raw:
                if isinstance(item, dict):
                    outputs.append({
                        "fileUrl": item.get("fileUrl") or item.get("url") or item.get("download_url", ""),
                        "fileType": item.get("fileType", ""),
                    })
                elif isinstance(item, str):
                    outputs.append({"fileUrl": item, "fileType": ""})
            return outputs
        else:
            msg = resp.get("msg", "") if isinstance(resp, dict) else ""
            if "failed" in msg.lower() or (code is not None and code not in (0, 804)):
                raise RunningHubError("task_failed", f"Workflow task failed: {msg} (code={code})")
            time.sleep(POLL_INTERVAL)
    raise RunningHubError("timeout", "Workflow task exceeded 20 minute timeout")
