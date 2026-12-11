"""Read a FabLoom protocol block and check correlated JSON command replies."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path


FIELD_TYPES = {"string", "integer", "number", "boolean"}
ENVELOPE = {"ack", "seq", "err"}
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


class _ObjectPairs(list):
    """Keep JSON objects distinct from arrays until duplicate keys can be located."""


def _unpack(value, path):
    if isinstance(value, _ObjectPairs):
        result = {}
        for name, item in value:
            child = f"{path}.{name}"
            if name in result:
                raise ValueError(f"{child}: duplicate JSON key")
            result[name] = _unpack(item, child)
        return result
    if isinstance(value, list):
        return [_unpack(item, f"{path}[{index}]") for index, item in enumerate(value)]
    return value


def _keys(obj, path, required, optional=()):
    if not isinstance(obj, dict):
        raise ValueError(f"{path}: expected an object")
    for name in required:
        if name not in obj:
            raise ValueError(f"{path}.{name}: missing definition")
    for name in obj:
        if name not in required and name not in optional:
            raise ValueError(f"{path}.{name}: unknown definition")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _validate_schema(schema):
    _keys(schema, "protocol", ("version", "errors", "commands"))
    if not _text(schema["version"]):
        raise ValueError("protocol.version: expected a non-empty string")
    errors = schema["errors"]
    if not isinstance(errors, dict) or "0" not in errors:
        raise ValueError('protocol.errors: expected an object including success code "0"')
    for code, description in errors.items():
        if not re.fullmatch(r"0|-?[1-9][0-9]*", code) or not _text(description):
            raise ValueError(f"protocol.errors.{code}: expected a decimal integer key and a non-empty meaning")

    commands = schema["commands"]
    if not isinstance(commands, dict) or not commands:
        raise ValueError("protocol.commands: expected at least one command")
    for name, command in commands.items():
        path = f"protocol.commands.{name}"
        if not _text(name):
            raise ValueError("protocol.commands: empty command name")
        _keys(command, path, ("reply",), ("errors",))
        if "errors" in command:
            codes = command["errors"]
            if not isinstance(codes, list):
                raise ValueError(f"{path}.errors: expected a list of permitted nonzero error codes")
            for index, code in enumerate(codes):
                if type(code) is not int or code == 0 or str(code) not in errors or code in codes[:index]:
                    raise ValueError(f"{path}.errors[{index}]: expected a unique nonzero code declared in protocol.errors")
        reply = command["reply"]
        if not isinstance(reply, dict):
            raise ValueError(f"{path}.reply: expected a field map (use {{}} for an acknowledgement only)")
        for field, definition in reply.items():
            field_path = f"{path}.reply.{field}"
            if not _text(field) or field in ENVELOPE:
                raise ValueError(f"{field_path}: field name is empty or reserved for the reply envelope")
            _keys(definition, field_path, ("type", "required"), ("unit",))
            kind = definition["type"]
            if not isinstance(kind, str) or kind.removesuffix("[]") not in FIELD_TYPES:
                raise ValueError(f"{field_path}.type: expected string, integer, number, boolean, or a typed array such as string[]")
            if type(definition["required"]) is not bool:
                raise ValueError(f"{field_path}.required: expected a boolean")
            if "unit" in definition and (kind.removesuffix("[]") not in {"integer", "number"} or not _text(definition["unit"])):
                raise ValueError(f"{field_path}.unit: expected a non-empty unit for a numeric field")


def parse_protocol(markdown: str) -> dict | None:
    """Return the opted-in schema; ordinary Markdown/code samples are left alone."""
    lines = markdown.splitlines()
    fence = ""
    start = 0
    selected = False
    schema = None
    for index, line in enumerate(lines):
        match = FENCE.fullmatch(line)
        if match is None:
            continue
        marks, label = match.groups()
        if not fence:
            fence, start = marks, index
            info = label.split()
            selected = bool(info and info[0] == "fabloom-protocol")
            if selected and len(info) != 1:
                raise ValueError(f"protocol line {index + 1}: expected only fabloom-protocol after the opening fence")
            if selected and schema is not None:
                raise ValueError(f"protocol line {index + 1}: duplicate fabloom-protocol block")
        elif marks[0] == fence[0] and len(marks) >= len(fence) and not label.strip():
            if selected:
                try:
                    pairs = json.loads("\n".join(lines[start + 1:index]), object_pairs_hook=_ObjectPairs)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"protocol line {start + 1 + exc.lineno}, column {exc.colno}: {exc.msg}") from exc
                schema = _unpack(pairs, "protocol")
                _validate_schema(schema)
            fence, selected = "", False
    if selected:
        raise ValueError(f"protocol line {start + 1}: unclosed fabloom-protocol block")
    return schema


def read_protocol(path: Path) -> dict:
    schema = parse_protocol(path.read_text(encoding="utf-8-sig"))
    if schema is None:
        raise ValueError(f"{path}: missing fabloom-protocol block")
    return schema


def _matches(value, kind):
    if kind == "number":
        return type(value) is int or (type(value) is float and math.isfinite(value))
    return type(value) is {"string": str, "integer": int, "boolean": bool}[kind]


def validate_reply(schema: dict, command: str, reply: dict) -> None:
    """Check the envelope and declared success fields. Callers evaluate board-specific values."""
    if command not in schema["commands"]:
        raise ValueError(f"protocol.commands.{command}: unknown command")
    if not isinstance(reply, dict) or reply.get("ack") != command:
        raise ValueError(f"{command}.ack: expected {command!r}")
    if type(reply.get("seq")) is not int:
        raise ValueError(f"{command}.seq: expected an integer")
    err = reply.get("err")
    if type(err) is not int or str(err) not in schema["errors"]:
        raise ValueError(f"{command}.err: expected a declared integer error code, received {err!r}")
    definition = schema["commands"][command]
    if err != 0:
        if "errors" in definition and err not in definition["errors"]:
            raise ValueError(f"{command}.err: code {err} is not permitted for this command")
        return
    for name, field in definition["reply"].items():
        path = f"{command}.{name}"
        if name not in reply:
            if field["required"]:
                raise ValueError(f"{path}: missing required reply field")
            continue
        kind, value = field["type"], reply[name]
        if kind.endswith("[]"):
            if not isinstance(value, list):
                raise ValueError(f"{path}: expected {kind}")
            for index, item in enumerate(value):
                if not _matches(item, kind[:-2]):
                    raise ValueError(f"{path}[{index}]: expected {kind[:-2]}")
        elif not _matches(value, kind):
            raise ValueError(f"{path}: expected {kind}")
