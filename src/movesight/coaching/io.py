"""Strict public JSON helpers with canonical contract errors."""
from ._core.io import dumps, jsonable, write_json, write_jsonl
from ._core import io as _io
from ._boundary import invoke

def decode(cls,value,path="root"):
    return invoke(_io.decode,cls,value,path)

def loads(text):
    return invoke(_io.loads,text)
