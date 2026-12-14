"""Tests for emoo.kb_docs (register / delete / permission)."""

from typing import Any

import httpx
import pytest
import respx

from emoo import EmooError
from emoo.kb_docs import (
    AudienceType,
    DocPermissionAudience,
    DocPermissionSetting,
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
        # 本接口存在的意义：换的是源文件，不是文档
        assert doc.doc_key == "dk_xxx"
        assert doc.file_key == "fk_xxx2"
        assert doc.extra is not None
        assert doc.extra.file_size == 204800
    await client.close()


@pytest.mark.asyncio
async def test_replace_file_omits_unset_mime_type() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/kb-file/dk_xxx/file").mock(
            return_value=httpx.Response(200, json=envelope(_doc_payload()))
        )
        await client.kb_docs.replace_file(
            doc_key="dk_xxx", file_key="fk_xxx2", file_name="report.pdf", file_size=1
        )

        assert body_of(route) == {
            "file_key": "fk_xxx2",
            "file_name": "report.pdf",
            "file_size": 1,
        }
    await client.close()


@pytest.mark.asyncio
async def test_replace_file_without_edit_permission_raises() -> None:
    """4042 = 既不是上传者本人，也没有文档编辑权。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/data/kb-file/dk_xxx/file").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4042, "message": "permission_denied", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_docs.replace_file(
                doc_key="dk_xxx", file_key="fk_xxx2", file_name="a.pdf", file_size=1
            )
        assert exc.value.code == 4042
    await client.close()


# --------------------------------------------------------------------------
# DocsAPI.update
# --------------------------------------------------------------------------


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
    """两项都不传在本地就拦掉，不浪费一次请求（不挂任何 mock，发出去就会连不上）。"""
    client = make_emoo()
    with pytest.raises(ValueError):
        await client.kb_docs.update(doc_key="dk_xxx")
    await client.close()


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
