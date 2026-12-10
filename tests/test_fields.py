"""Tests for emoo.fields（字段值解析纯函数）。

锁住各形态的解析行为，任何让 helper 更宽松或不一致的修改，CI 立刻红。
"""

from decimal import Decimal

from emoo.fields import CENT, is_true, money, select_label


def test_cent_locked_to_two_decimal_places() -> None:
    """CENT 必须是 0.01——金额量化精度的锁。改 = 影响所有金额舍入。"""
    assert CENT == Decimal("0.01")


def test_money_passes_through_str_to_avoid_float_drift() -> None:
    """float 0.1+0.2 ≠ 0.3；经 str 中转后 Decimal 精确。"""
    assert money(3.14) == Decimal("3.14")
    assert money(0.1) + money(0.2) == Decimal("0.3")


def test_money_accepts_int_and_str() -> None:
    assert money(100) == Decimal("100.00")
    assert money("1234.5") == Decimal("1234.50")


def test_money_quantizes_to_cents() -> None:
    assert money(1.999) == Decimal("2.00")
    assert money("0.1") == Decimal("0.10")


def test_is_true_accepts_emoo_boolean_variants() -> None:
    """emoo boolean 字段可能以 True / 1 / "true" / {"value": true} 形态返回。"""
    assert is_true(True) is True
    assert is_true(1) is True
    assert is_true("true") is True
    assert is_true({"value": True}) is True
    assert is_true({"value": "true"}) is True
    assert is_true({"value": 1}) is True


def test_is_true_rejects_falsey_variants() -> None:
    """非真值形态统一返 False。"""
    assert is_true(False) is False
    assert is_true(0) is False
    assert is_true("") is False
    assert is_true(None) is False
    assert is_true({"value": False}) is False
    assert is_true({}) is False


def test_select_label_extracts_label_from_dict() -> None:
    """emoo select 字段返回 {value, label}；业务需要 label。"""
    assert select_label({"value": "active", "label": "在职"}) == "在职"
    assert select_label({"value": "x", "label": "X"}) == "X"


def test_select_label_multiple_select_joins_labels() -> None:
    """多选 SELECT 字段返回 {value, label} 数组，label 逗号拼接。"""
    assert (
        select_label([{"value": "a", "label": "技术"}, {"value": "b", "label": "管理"}])
        == "技术, 管理"
    )
    assert select_label([]) == ""


def test_select_label_passes_through_other_types() -> None:
    """非 dict 形态原样转字符串；None / "" 统一返空。"""
    assert select_label(None) == ""
    assert select_label("") == ""
    assert select_label("直接字符串") == "直接字符串"
    assert select_label(42) == "42"


def test_select_label_missing_label_returns_empty() -> None:
    assert select_label({"value": "x"}) == ""
    assert select_label({"value": "x", "label": None}) == ""
