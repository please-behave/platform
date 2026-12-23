"""Check a document against the JSON Schema keywords that state/platform.schema.json uses."""

import re
from typing import cast

ANNOTATIONS = {"$schema", "$defs", "title", "description"}
TYPES: dict[str, type] = {"object": dict, "integer": int, "string": str, "boolean": bool}
SUPPORTED = ANNOTATIONS | {"$ref", "type", "properties", "required", "additionalProperties", "pattern", "minimum"}


def violations(value: object, schema: dict[str, object], root: dict[str, object], path: str = "$") -> list[str]:
    """Return one message per violation; an unknown keyword is an error, because it would go unchecked."""
    unknown = schema.keys() - SUPPORTED
    if unknown:
        message = f"unsupported keywords at {path}: {sorted(unknown)}"
        raise ValueError(message)
    if "$ref" in schema:
        name = str(schema["$ref"]).removeprefix("#/$defs/")
        return violations(value, cast("dict[str, dict[str, object]]", root["$defs"])[name], root, path)
    expected = str(schema["type"])
    if not isinstance(value, TYPES[expected]) or (expected == "integer" and isinstance(value, bool)):
        return [f"{path} is no {expected}"]
    if isinstance(value, dict):
        return object_violations(cast("dict[str, object]", value), schema, root, path)
    if isinstance(value, str) and re.search(str(schema.get("pattern", "")), value) is None:
        return [f"{path} does not match its pattern"]
    if isinstance(value, int) and value < cast("int", schema.get("minimum", value)):
        return [f"{path} is too small"]
    return []


def object_violations(value: dict[str, object], schema: dict[str, object], root: dict[str, object], path: str) -> list[str]:
    properties = cast("dict[str, dict[str, object]]", schema["properties"])
    found = [f"{path}.{name} is missing" for name in cast("list[str]", schema["required"]) if name not in value]
    found += [f"{path}.{name} is unknown" for name in value if name not in properties]
    for name, member in value.items():
        if name in properties:
            found += violations(member, properties[name], root, f"{path}.{name}")
    return found
