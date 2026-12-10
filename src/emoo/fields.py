"""emoo 记录字段值解析 helper（纯函数，不发请求）。

emoo OpenAPI 的字段返回值有多种「非纯 Python」形态（多态说明见
kb_table_records/swagger.json 与 kb_table_records/types.py），每个业务都要
解析，统一收口在这里：

  - SELECT 字段返回 {"value": "x", "label": "X"}（多选返回数组），业务要的是 label
  - boolean 字段返回 True / 1 / "true" / {"value": true} 等多种形态
  - 金额计算必须用 Decimal（float 有二进制误差），统一量化到分

业务专属逻辑（日期解析、record_key 反查、状态机校验）形态差异大，不在这里。
"""

from decimal import Decimal

__all__ = ["CENT", "money", "is_true", "select_label"]

CENT = Decimal("0.01")


def money(v) -> Decimal:
    """float → Decimal（经 str 中转避免二进制误差），量化到分。"""
    return Decimal(str(v)).quantize(CENT)


def is_true(v) -> bool:
    """解析 emoo boolean 字段。接受 True / 1 / "true" / {"value": true} 等形态。"""
    if v is True or v == 1 or v == "true":
        return True
    if isinstance(v, dict):
        return v.get("value") in (True, "true", 1)
    return False


def select_label(v) -> str:
    """emoo select 字段返回 {value, label}，取 label；多选数组逗号拼接；
    其他形态原样转字符串，None / "" 统一返空。"""
    if isinstance(v, list):
        return ", ".join(select_label(item) for item in v)
    if isinstance(v, dict):
        return str(v.get("label") or "")
    if v is None or v == "":
        return ""
    return str(v)
