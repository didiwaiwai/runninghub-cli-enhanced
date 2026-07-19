"""JSON output helpers."""
import json
import sys


def print_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def print_error(error_key, message):
    print_json({"error": error_key, "message": message})
