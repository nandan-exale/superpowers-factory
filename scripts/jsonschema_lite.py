"""A small JSON Schema (draft-07) validator, standard library only.

It implements the keywords Cursor's plugin manifest schema uses, and reports a problem for any other
keyword rather than passing silently. `format` is an annotation here: it is not checked.
"""

import json
import re

TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
}
ANNOTATIONS = {"$schema", "$id", "$defs", "title", "description", "format"}
ASSERTIONS = {"type", "required", "properties", "additionalProperties", "items", "oneOf", "const",
              "pattern", "minLength", "minProperties", "uniqueItems", "$ref"}
KNOWN = ANNOTATIONS | ASSERTIONS


def resolve(root, ref):
    if not ref.startswith("#/"):
        raise KeyError(ref)
    node = root
    for part in ref[2:].split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def unsupported(schema, root, where="#"):
    """Problems for keywords or $refs in `schema` that validate() does not implement."""
    if not isinstance(schema, dict):
        return []
    problems = [f"schema {where}: keyword {key!r} is not implemented by the validator"
                for key in schema if key not in KNOWN]
    if "$ref" in schema:
        try:
            resolve(root, schema["$ref"])
        except (KeyError, TypeError):
            problems.append(f"schema {where}: $ref {schema['$ref']!r} is not a local #/ reference that resolves")
    subschemas = [(f"{where}/properties/{name}", sub) for name, sub in schema.get("properties", {}).items()]
    subschemas += [(f"{where}/$defs/{name}", sub) for name, sub in schema.get("$defs", {}).items()]
    subschemas += [(f"{where}/oneOf/{i}", sub) for i, sub in enumerate(schema.get("oneOf", []))]
    subschemas += [(f"{where}/{key}", schema[key]) for key in ("items", "additionalProperties") if key in schema]
    for sub_where, sub in subschemas:
        problems += unsupported(sub, root, sub_where)
    return problems


def validate(instance, schema):
    """One problem string per violation, each starting with the JSON path of the field (`$` is the root)."""
    problems = unsupported(schema, schema)
    return problems or check(instance, schema, schema, "$")


def child(path, key):
    return f"{path}.{key}" if path != "$" else key


def check(value, schema, root, path):
    if "$ref" in schema:  # draft-07: siblings of $ref are ignored
        return check(value, resolve(root, schema["$ref"]), root, path)
    if "type" in schema:
        wanted = [schema["type"]] if isinstance(schema["type"], str) else schema["type"]
        if not any(TYPES[t](value) for t in wanted):
            return [f"{path}: expected {' or '.join(wanted)}, got {type(value).__name__}"]
    problems = []
    if "const" in schema and value != schema["const"]:
        problems.append(f"{path}: must equal {json.dumps(schema['const'])}")
    if "oneOf" in schema:
        matching = sum(not check(value, sub, root, path) for sub in schema["oneOf"])
        if matching != 1:
            problems.append(f"{path}: matches {matching} of {len(schema['oneOf'])} oneOf alternatives, need exactly 1")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            problems.append(f"{path}: shorter than {schema['minLength']} characters")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            problems.append(f"{path}: does not match pattern {schema['pattern']}")
    if isinstance(value, list):
        if schema.get("uniqueItems") and len({json.dumps(item, sort_keys=True) for item in value}) != len(value):
            problems.append(f"{path}: items are not unique")
        if "items" in schema:
            for i, item in enumerate(value):
                problems += check(item, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        problems += check_object(value, schema, root, path)
    return problems


def check_object(value, schema, root, path):
    problems = [f"{child(path, name)}: required field missing" for name in schema.get("required", []) if name not in value]
    if len(value) < schema.get("minProperties", 0):
        problems.append(f"{path}: needs at least {schema['minProperties']} properties")
    properties = schema.get("properties", {})
    extra = schema.get("additionalProperties", True)
    for name, item in value.items():
        if name in properties:
            problems += check(item, properties[name], root, child(path, name))
        elif extra is False:
            problems.append(f"{child(path, name)}: property not allowed")
        elif isinstance(extra, dict):
            problems += check(item, extra, root, child(path, name))
    return problems
