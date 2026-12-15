"""Tests for emoo.kb_docs (register / replace / update / delete / permission)."""

from copy import deepcopy
from typing import Any, get_type_hints

import httpx
import pytest
import respx
from pydantic import TypeAdapter

from emoo import EmooError, describe
from emoo.catalog import _index
from emoo.kb_docs import (
    AudienceType,
    DocPermissionAudience,
    DocPermissionSetting,
    DocsAPI,
    KbFileDoc,
)
from tests.helpers import (
    BASE_URL,
    body_of,
    envelope,
    make_emoo,
)


def _doc_payload(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 101,
        "doc_key": "dk_xxx",
        "ws_app_id": 7,
        "title": "report.pdf",
        "summary": None,
        "file_key": "fk_xxx1",
        "extra": {
            "file_name": "report.pdf",
            "file_size": 102400,
            "mime_type": "application/pdf",
        },
        "scope": "enterprise",
        "folder_id": 5,
        "folder_order": 1,
        "created_at": "2026-08-11T10:00:00Z",
        "updated_at": "2026-08-11T10:00:00Z",
        "deleted_at": None,
    }
    base.update(over)
    return base


# --------------------------------------------------------------------------
# DocsAPI.register
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_minimal() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/kb-file").mock(
            return_value=httpx.Response(
                200, json=envelope(_doc_payload(folder_id=None))
            )
        )
        doc = await client.kb_docs.register(
            file_key="fk_xxx1", file_name="report.pdf", file_size=102400
        )

        # 可选字段不传不带
        assert body_of(route) == {
            "file_key": "fk_xxx1",
            "file_name": "report.pdf",
            "file_size": 102400,
        }
        assert isinstance(doc, KbFileDoc)
        assert doc.doc_key == "dk_xxx"
        assert doc.folder_id is None
        assert doc.extra is not None
        assert doc.extra.mime_type == "application/pdf"
    await client.close()


@pytest.mark.asyncio
async def test_register_optional_fields() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/kb-file").mock(
            return_value=httpx.Response(200, json=envelope(_doc_payload()))
        )
        await client.kb_docs.register(
            file_key="fk_xxx1",
            file_name="report.pdf",
            file_size=102400,
            mime_type="application/pdf",
            folder_id=5,
            title="2026 Q2 报告",
        )

        assert body_of(route) == {
            "file_key": "fk_xxx1",
            "file_name": "report.pdf",
            "file_size": 102400,
            "mime_type": "application/pdf",
            "folder_id": 5,
            "title": "2026 Q2 报告",
        }
    await client.close()


@pytest.mark.asyncio
async def test_register_bad_extension_raises() -> None:
    """4015 = 扩展名不在白名单，data 带 ext。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/kb-file").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4015,
                    "message": "invalid_params",
                    "data": {"ext": "exe"},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.register(
                file_key="fk_xxx1", file_name="tool.exe", file_size=10
            )
        assert exc.value.code == 4015
    await client.close()


@pytest.mark.asyncio
async def test_register_unconfirmed_file_key_raises() -> None:
    """4041 = file_key 未确认上传。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/kb-file").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4041, "message": "file_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.register(
                file_key="fk_missing", file_name="a.pdf", file_size=10
            )
        assert exc.value.code == 4041
    await client.close()


# --------------------------------------------------------------------------
# DocsAPI.replace_file
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_replace_file_keeps_doc_identity() -> None:
    """换源文件：doc_key 不变，file_key 与 extra 换新。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx/file").mock(
            return_value=httpx.Response(
                200,
                json=envelope(
                    _doc_payload(
                        file_key="fk_xxx2",
                        extra={
                            "file_name": "report.pdf",
                            "file_size": 204800,
                            "mime_type": "application/pdf",
                        },
                    )
                ),
            )
        )
        doc = await client.kb_docs.replace_file(
            doc_key="dk_xxx",
            file_key="fk_xxx2",
            file_name="report.pdf",
            file_size=204800,
            mime_type="application/pdf",
        )

        assert body_of(route) == {
            "file_key": "fk_xxx2",
            "file_name": "report.pdf",
            "file_size": 204800,
            "mime_type": "application/pdf",
        }
        assert isinstance(doc, KbFileDoc)
        assert doc.id == 101
        assert doc.doc_key == "dk_xxx"
        assert doc.folder_id == 5
        assert doc.file_key == "fk_xxx2"
        assert doc.extra is not None
        assert doc.extra.file_size == 204800
    await client.close()


@pytest.mark.asyncio
async def test_replace_same_file_with_incomplete_metadata() -> None:
    """相同 file_key 的响应可能仍是旧文档的元数据。"""
    async with make_emoo() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx/file").respond(
            200, json=envelope(_doc_payload(extra={"file_name": "report.pdf", "file_size": None}))
        )
        doc = await client.kb_docs.replace_file(
            doc_key="dk_xxx", file_key="fk_xxx1", file_name="report.pdf", file_size=1
        )
        assert body_of(route) == {
            "file_key": "fk_xxx1",
            "file_name": "report.pdf",
            "file_size": 1,
        }
        assert doc.extra is not None and doc.extra.file_size is None
        assert route.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "message"), [(4041, "file_not_found"), (4042, "permission_denied")])
async def test_replace_file_business_error(code, message) -> None:
    async with make_emoo() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx/file").respond(
            200, json={"code": code, "message": message, "data": None}
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.replace_file(
                doc_key="dk_xxx", file_key="fk_xxx2", file_name="a.pdf", file_size=1
            )
        assert exc.value.code == code
        assert route.call_count == 1


# --------------------------------------------------------------------------
# DocsAPI.update
# --------------------------------------------------------------------------


def test_update_folder_id_annotation() -> None:
    adapter = TypeAdapter(get_type_hints(DocsAPI.update)["folder_id"])
    assert adapter.validate_python(None) is None
    assert adapter.validate_python(9) == 9


def test_update_schema_explains_folder_errors_without_changing_snapshot() -> None:
    raw = _index()["updateKbFile"][3]
    before = deepcopy(raw)
    spec = describe("updateKbFile")
    folder = spec["components"]["schemas"]["KbFileUpdateRequest"]["properties"]["folder_id"]
    response = spec["operation"]["responses"]["200"]
    for item in (folder, response):
        assert "4012" in item["description"]
        assert "4205" in item["description"]
    assert raw == before


@pytest.mark.parametrize("operation", ["updateKbFile", "replaceKbFile"])
def test_file_schema_allows_null_legacy_metadata(operation) -> None:
    schemas = describe(operation)["components"]["schemas"]
    extra = schemas["KbFileExtra"]["properties"]
    for key in ("file_name", "file_size", "mime_type"):
        assert extra[key].get("nullable") is True
    if operation == "replaceKbFile":
        request = schemas["KbFileReplaceRequest"]
        for key in ("file_name", "file_size"):
            assert key in request["required"]
            assert not request["properties"][key].get("nullable")


@pytest.mark.parametrize(("extra", "name", "size"), [
    ({}, None, None),
    ({"file_name": "old.pdf"}, "old.pdf", None),
    ({"file_name": None, "file_size": 0}, None, 0),
])
async def test_update_title_and_folder_with_legacy_metadata(extra, name, size) -> None:
    async with make_emoo() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx").respond(
            200, json=envelope(_doc_payload(title="报告", folder_id=9, extra=extra))
        )
        doc = await client.kb_docs.update(doc_key="dk_xxx", title="报告", folder_id=9)
        assert body_of(route) == {"title": "报告", "folder_id": 9}
        assert doc.title == "报告" and doc.folder_id == 9
        assert doc.extra is not None
        assert (doc.extra.file_name, doc.extra.file_size) == (name, size)
        assert route.call_count == 1


@pytest.mark.parametrize(("code", "message", "data"), [
    (4012, "data_not_found", {"folder_id": 9}),
    (4205, "base_folder_not_found", None),
    (4042, "permission_denied", None),
])
async def test_update_folder_business_error(code, message, data) -> None:
    async with make_emoo() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx").respond(
            200, json={"code": code, "message": message, "data": data}
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.update(doc_key="dk_xxx", folder_id=9)
        assert exc.value.code == code
        assert exc.value.message == message
        assert exc.value.data == data
        assert route.call_count == 1


@pytest.mark.asyncio
async def test_update_title_only() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx").mock(
            return_value=httpx.Response(
                200, json=envelope(_doc_payload(title="2026 年报.pdf"))
            )
        )
        doc = await client.kb_docs.update(doc_key="dk_xxx", title="2026 年报.pdf")

        # 没传 folder_id 就不该出现在 body 里（PATCH 语义：不传=不改）
        assert body_of(route) == {"title": "2026 年报.pdf"}
        assert doc.title == "2026 年报.pdf"
    await client.close()


@pytest.mark.asyncio
async def test_update_move_to_folder() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx").mock(
            return_value=httpx.Response(200, json=envelope(_doc_payload(folder_id=9)))
        )
        doc = await client.kb_docs.update(doc_key="dk_xxx", folder_id=9)

        assert body_of(route) == {"folder_id": 9}
        assert doc.folder_id == 9
    await client.close()


@pytest.mark.asyncio
async def test_update_move_to_root_sends_explicit_null() -> None:
    """folder_id=None = 移到根，必须显式发 null，不能当成「不改」省掉。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx").mock(
            return_value=httpx.Response(
                200, json=envelope(_doc_payload(folder_id=None))
            )
        )
        doc = await client.kb_docs.update(doc_key="dk_xxx", folder_id=None)

        assert body_of(route) == {"folder_id": None}
        assert doc.folder_id is None
    await client.close()


@pytest.mark.asyncio
async def test_update_requires_at_least_one_field() -> None:
    async with make_emoo() as client, respx.mock(base_url=BASE_URL) as router:
        with pytest.raises(ValueError):
            await client.kb_docs.update(doc_key="dk_xxx")
        assert not router.calls


# --------------------------------------------------------------------------
# DocsAPI.delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_returns_true() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/data/kb-file").mock(
            return_value=httpx.Response(
                200, json=envelope({"deleted": True})
            )
        )
        deleted = await client.kb_docs.delete(doc_key="dk_xxx")

        assert body_of(route) == {"doc_key": "dk_xxx"}
        assert deleted is True
    await client.close()


@pytest.mark.asyncio
async def test_delete_not_found_raises() -> None:
    """4012 = doc_key 不存在或不属于当前应用。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.delete("/open-api/v1/data/kb-file").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4012,
                    "message": "data_not_found",
                    "data": {"doc_key": "dk_missing"},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.delete(doc_key="dk_missing")
        assert exc.value.code == 4012
    await client.close()


# --------------------------------------------------------------------------
# DocsAPI.get_permission / set_permission
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_permission_parses_setting() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/kb-file/dk_xxx/permission").mock(
            return_value=httpx.Response(
                200,
                json=envelope(
                    {
                        "visible": {
                            "type": "specified",
                            "user_open_ids": ["ou_x1", "ou_x2"],
                            "group_ids": [3],
                        },
                        "deletable": {"type": "none", "user_open_ids": [], "group_ids": []},
                    }
                ),
            )
        )
        setting = await client.kb_docs.get_permission(doc_key="dk_xxx")

        assert route.calls.last.request.url.path == (
            "/open-api/v1/data/kb-file/dk_xxx/permission"
        )
        assert isinstance(setting, DocPermissionSetting)
        assert setting.visible.type is AudienceType.SPECIFIED
        assert setting.visible.user_open_ids == ["ou_x1", "ou_x2"]
        assert setting.deletable.type is AudienceType.NONE
    await client.close()


@pytest.mark.asyncio
async def test_get_permission_denied_raises() -> None:
    """4042 = 非 workspace 超管。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/data/kb-file/dk_xxx/permission").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4042, "message": "permission_denied", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.get_permission(doc_key="dk_xxx")
        assert exc.value.code == 4042
    await client.close()


@pytest.mark.asyncio
async def test_set_permission_models_dump() -> None:
    """DocPermissionAudience 模型入参：exclude_unset（none 不带空列表）+ enum 落值。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx/permission").mock(
            return_value=httpx.Response(200, json=envelope({}))
        )
        await client.kb_docs.set_permission(
            doc_key="dk_xxx",
            visible=DocPermissionAudience(
                type=AudienceType.SPECIFIED,
                user_open_ids=["ou_x1"],
                group_ids=[3],
            ),
            deletable=DocPermissionAudience(type=AudienceType.NONE),
        )

        assert body_of(route) == {
            "visible": {
                "type": "specified",
                "user_open_ids": ["ou_x1"],
                "group_ids": [3],
            },
            "deletable": {"type": "none"},
        }
    await client.close()


@pytest.mark.asyncio
async def test_set_permission_dict_passthrough() -> None:
    """dict 入参原样透传。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx/permission").mock(
            return_value=httpx.Response(200, json=envelope({}))
        )
        await client.kb_docs.set_permission(
            doc_key="dk_xxx",
            visible={"type": "all"},
            deletable={"type": "none"},
        )

        assert body_of(route) == {
            "visible": {"type": "all"},
            "deletable": {"type": "none"},
        }
    await client.close()


@pytest.mark.asyncio
async def test_set_permission_invalid_open_id_raises() -> None:
    """4210 = user_open_ids 含工作区内不存在的 open_id。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/data/kb-file/dk_xxx/permission").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4210,
                    "message": "base_open_id_invalid",
                    "data": {"invalid_open_ids": ["ou_bad"]},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.set_permission(
                doc_key="dk_xxx",
                visible={"type": "specified", "user_open_ids": ["ou_bad"]},
                deletable={"type": "none"},
            )
        assert exc.value.code == 4210
    await client.close()
