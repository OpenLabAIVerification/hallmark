"""Strict JSON records shared by the workbench, launch plan and local HTTP API."""

import json


def parse_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON field")
            result[key] = value
        return result

    def constant(_value):
        raise ValueError("Nonfinite JSON number")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def read_json(path, limit=2 * 1024**2):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Missing, unsafe or oversized result file")
    value = parse_json(path.read_text())
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value
