"""Strict JSON DTO decoding and portable, explicit artifact serialization."""
import json
import math
import types
from dataclasses import asdict, fields, is_dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Union, get_args, get_origin, get_type_hints
from .errors import ContractError


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("DUPLICATE_JSON_KEY", key)
        result[key] = value
    return result


def loads(text: str):
    def invalid_constant(value):
        raise ContractError("NONFINITE_JSON_NUMBER", value)
    return json.loads(text, object_pairs_hook=_pairs, parse_constant=invalid_constant)


@lru_cache(maxsize=64)
def _hints(cls):
    return get_type_hints(cls)


def decode(cls, value, path="root"):
    origin, args = get_origin(cls), get_args(cls)
    if origin in (Union, types.UnionType):
        for option in args:
            try:
                return decode(option, value, path)
            except (ContractError, ValueError, TypeError):
                pass
        raise ContractError("JSON_TYPE_MISMATCH", path)
    if origin is Literal:
        if value not in args or not any(type(value) is type(x) for x in args):
            raise ContractError("INVALID_ENUM", path)
        return value
    if origin is tuple:
        if type(value) is not list or len(args) != 2 or args[1] is not Ellipsis:
            raise ContractError("INVALID_JSON_ARRAY", path)
        return tuple(decode(args[0], item, f"{path}[{i}]") for i, item in enumerate(value))
    if is_dataclass(cls):
        if type(value) is not dict:
            raise ContractError("INVALID_JSON_OBJECT", path)
        declared = fields(cls)
        if set(value) != {f.name for f in declared}:
            raise ContractError("JSON_FIELDS_MISMATCH", path)
        parsed = {f.name: decode(_hints(cls)[f.name], value[f.name], path+"."+f.name)
                  for f in declared}
        result = cls(**{f.name: parsed[f.name] for f in declared if f.init})
        for f in declared:
            if not f.init and getattr(result, f.name) != parsed[f.name]:
                raise ContractError("FIXED_FIELD_MISMATCH", path+"."+f.name)
        return result
    if cls is float:
        if type(value) not in (float, int) or not math.isfinite(value):
            raise ContractError("INVALID_JSON_NUMBER", path)
        return float(value)
    if cls in (str, int, bool, type(None)):
        if type(value) is not cls:
            raise ContractError("JSON_TYPE_MISMATCH", path)
        return value
    raise ContractError("UNSUPPORTED_JSON_TYPE", str(cls))


def jsonable(value):
    return asdict(value) if is_dataclass(value) and not isinstance(value, type) else value


def dumps(value, *, pretty=False) -> str:
    return json.dumps(jsonable(value), ensure_ascii=False, allow_nan=False,
                      sort_keys=True, indent=2 if pretty else None)


def write_json(path: str | Path, value) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(value, pretty=True)+"\n", encoding="utf-8")


def write_jsonl(path: str | Path, rows) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(dumps(row)+"\n")
