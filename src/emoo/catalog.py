"""随包提供公开契约，按 operationId 查询，避免拼接任意 URL。"""

import json
import re
from copy import deepcopy
from functools import cache
from pathlib import Path

from ._base import segment


@cache
def _index():
    result = {}
    for file in sorted(Path(__file__).with_name("specs").glob("*.swagger.json")):
        doc = json.loads(file.read_text(encoding="utf-8"))
        for path, methods in doc["paths"].items():
            for method, op in methods.items():
                if method not in {"get", "post", "put", "patch", "delete"}:
                    continue
                name = op["operationId"]
                if name in result:
                    raise ValueError(f"重复 operationId {name}")
                result[name] = (method.upper(), path, op, doc)
    return result


def operations() -> dict[str, str]:
    return {name: f"{method} {path}  {op.get('summary', '')}"
            for name, (method, path, op, _) in _index().items()}


def describe(name: str) -> dict:
    """只带回该操作引用的组件，方便开发助手离线读取。"""
    method, path, op, doc = _index()[name]
    result = {"method": method, "path": path, "operation": op, "components": {}}

    def visit(obj):
        if isinstance(obj, list):
            for item in obj:
                visit(item)
        elif isinstance(obj, dict):
            if "$ref" in obj:
                _, _, group, key, *_ = obj["$ref"].split("/")
                dest = result["components"].setdefault(group, {})
                if key not in dest:
                    dest[key] = doc["components"][group][key]
                    visit(dest[key])
            for value in obj.values():
                visit(value)

    visit(op)
    return deepcopy(result)


def endpoint(name: str, path: dict) -> tuple[str, str]:
    if name not in _index():
        raise ValueError(f"未知操作 {name}，用 python -m emoo schema 查看")
    method, template, _, _ = _index()[name]
    keys = set(re.findall(r"\{(\w+)\}", template))
    if keys != path.keys():
        raise ValueError(f"{name} 的 path 参数应为 {sorted(keys)}")
    return method, "/open-api/v1" + template.format(**{k: segment(v) for k, v in path.items()})
