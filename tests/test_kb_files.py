"""Tests for emoo.kb_files (file upload/confirm/download/extract)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.kb_files import (
    ExtractReason,
    ExtractStatus,
    FileConfirmSpec,
    FileUploadSpec,
    UploadInstruction,
    UploadMethod,
    upload_to_storage,
)

BASE_URL = "https://emoo.test"
STORAGE_URL = "https://storage.test"
DEFAULT_USER_ID = "ou_test_user"


def _client() -> Emoo:
    # 预填 token，不打 token 端点（token 获取/缓存流程由 kb_folders 专项测试覆盖）
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _upload_instruction(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "method": "PUT",
        "url": f"{STORAGE_URL}/fk_xxx1",
        "headers": {},
        "form_fields": {},
        "file_field": None,
    }
    base.update(over)
    return base


def _credentials_result(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "file_key": "fk_xxx1",
        "file_name": "report.pdf",
        "file_size": 102400,
        "mime_type": "application/pdf",
        "upload": _upload_instruction(),
    }
    base.update(over)
    return base


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


# --------------------------------------------------------------------------
# FilesAPI.upload_credentials
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_credentials_minimal() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/files/upload-credentials").mock(
            return_value=httpx.Response(
                200, json=_envelope([_credentials_result()])
            )
        )
        results = await client.kb_files.upload_credentials(
            [FileUploadSpec(file_name="report.pdf", file_size=102400)]
        )

        assert _body_of(route) == {
            "files": [{"file_name": "report.pdf", "file_size": 102400}]
        }
        assert len(results) == 1
        assert results[0].file_key == "fk_xxx1"
        assert results[0].upload.method is UploadMethod.PUT
    await client.close()


async def test_mixed_roster_credentials_and_confirmation():
    key = "roster_files/proof.pdf"
    roster = FileUploadSpec(file_name="proof.pdf", file_size=20, roster_file=True)
    ordinary = {"file_name": "report.pdf", "file_size": 102400}
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        credentials = router.post("/open-api/v1/data/files/upload-credentials").respond(json=_envelope([
            _credentials_result(file_name="proof.pdf", file_size=20, file_key=key), _credentials_result(),
        ]))
        confirm = router.post("/open-api/v1/data/files/confirm").respond(json=_envelope([
            {"file_key": key, "url": None}, {"file_key": "fk_xxx1", "url": STORAGE_URL},
        ]))
        uploads = await client.kb_files.upload_credentials([roster, ordinary])
        assert _body_of(credentials)["files"] == [
            {"file_name": "proof.pdf", "file_size": 20, "roster_file": True}, ordinary,
        ]
        results = await client.kb_files.confirm([
            FileConfirmSpec(file_key=f.file_key, file_name=f.file_name, file_size=f.file_size)
            for f in uploads
        ])
        assert _body_of(confirm)["files"][0] == {"file_key": key, "file_name": "proof.pdf", "file_size": 20}
        assert [r.url for r in results] == [None, STORAGE_URL]


async def test_roster_upload_stops_if_older_platform_returns_ordinary_key():
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/upload-credentials").respond(json=_envelope([_credentials_result()]))
        with pytest.raises(EmooError) as error:
            await client.kb_files.upload_credentials([
                {"file_name": "report.pdf", "file_size": 102400, "roster_file": True},
            ])
        assert error.value.code == "invalid_response"


@pytest.mark.asyncio
async def test_upload_credentials_dict_and_mime() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/files/upload-credentials").mock(
            return_value=httpx.Response(
                200, json=_envelope([_credentials_result()])
            )
        )
        await client.kb_files.upload_credentials(
            [
                {
                    "file_name": "report.pdf",
                    "file_size": 102400,
                    "mime_type": "application/pdf",
                }
            ]
        )

        # mime_type 应该带上（dict 路径不经过 exclude_unset）
        assert _body_of(route) == {
            "files": [
                {
                    "file_name": "report.pdf",
                    "file_size": 102400,
                    "mime_type": "application/pdf",
                }
            ]
        }
    await client.close()


@pytest.mark.asyncio
async def test_upload_credentials_spec_omits_unset_mime() -> None:
    """FileUploadSpec 走 exclude_unset：未传 mime_type 时不带。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/files/upload-credentials").mock(
            return_value=httpx.Response(
                200, json=_envelope([_credentials_result()])
            )
        )
        await client.kb_files.upload_credentials(
            [FileUploadSpec(file_name="report.pdf", file_size=102400)]
        )

        assert _body_of(route) == {
            "files": [{"file_name": "report.pdf", "file_size": 102400}]
        }
    await client.close()


@pytest.mark.asyncio
async def test_upload_credentials_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_files.upload_credentials([])
    await client.close()


@pytest.mark.asyncio
async def test_upload_credentials_rejects_too_many() -> None:
    client = _client()
    too_many = [
        FileUploadSpec(file_name=f"f{i}.bin", file_size=1) for i in range(21)
    ]
    with pytest.raises(ValueError):
        await client.kb_files.upload_credentials(too_many)
    await client.close()


# --------------------------------------------------------------------------
# FilesAPI.confirm
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_confirm_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/files/confirm").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [{"file_key": "fk_xxx1", "url": f"{STORAGE_URL}/dl/fk_xxx1"}]
                ),
            )
        )
        results = await client.kb_files.confirm(
            [
                FileConfirmSpec(
                    file_key="fk_xxx1",
                    file_name="report.pdf",
                    file_size=102400,
                )
            ]
        )

        assert _body_of(route) == {
            "files": [
                {
                    "file_key": "fk_xxx1",
                    "file_name": "report.pdf",
                    "file_size": 102400,
                }
            ]
        }
        assert results[0].url == f"{STORAGE_URL}/dl/fk_xxx1"
    await client.close()


@pytest.mark.asyncio
async def test_confirm_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_files.confirm([])
    await client.close()


# --------------------------------------------------------------------------
# FilesAPI.download_url
# --------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("file_key", ["fk_xxx1", "approval_uploads/202611/15/receipt.pdf"])
async def test_download_url_returns_string(file_key) -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/files/download-url").mock(
            return_value=httpx.Response(
                200, json=_envelope({"url": f"{STORAGE_URL}/dl/fk_xxx1"})
            )
        )
        url = await client.kb_files.download_url(file_key)

        assert url == f"{STORAGE_URL}/dl/fk_xxx1"
        assert route.calls.last.request.url.params["file_key"] == file_key
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
    await client.close()


@pytest.mark.asyncio
async def test_download_url_requires_file_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_files.download_url("")
    await client.close()


# --------------------------------------------------------------------------
# FilesAPI.extract_content
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_extract_content_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/files/extract-content").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        {"file_key": "fk_xxx1", "content": "第一章 报告概述\n..."},
                        {"file_key": "fk_xxx2", "content": ""},
                    ]
                ),
            )
        )
        results = await client.kb_files.extract_content(["fk_xxx1", "fk_xxx2"])

        assert _body_of(route) == {"file_keys": ["fk_xxx1", "fk_xxx2"]}
        # 与请求同序；空串 → empty；无 reason 只说明 emoo 未给出原因，原样为 None
        assert [(r.file_key, r.status, r.reason) for r in results] == [
            ("fk_xxx1", ExtractStatus.OK, None),
            ("fk_xxx2", ExtractStatus.EMPTY, None),
        ]
        assert results[0].content == "第一章 报告概述\n..."
        assert results[1].content == ""
    await client.close()


@pytest.mark.asyncio
async def test_extract_content_reason_passthrough() -> None:
    """空内容带的 reason 原样透传；枚举外的新取值不校验失败。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/extract-content").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        {"file_key": "fk_img", "content": "", "reason": "image_parse_skipped"},
                        {"file_key": "fk_new", "content": "", "reason": "future_reason"},
                        {"file_key": "fk_text", "content": "正文", "reason": "extract_failed"},
                    ]
                ),
            )
        )
        results = await client.kb_files.extract_content(
            ["fk_img", "fk_new", "fk_text"]
        )

        img, new, text = results
        assert img.status is ExtractStatus.EMPTY
        # str Enum：已知取值可直接比较
        assert img.reason == ExtractReason.IMAGE_PARSE_SKIPPED
        assert new.status is ExtractStatus.EMPTY
        assert new.reason == "future_reason"  # emoo 新增取值：整批结果不因此失败
        # swagger 约定 reason 只在空内容时出现；真带了也原样透传，由 caller 判断
        assert text.status is ExtractStatus.OK
        assert text.reason == ExtractReason.EXTRACT_FAILED
    await client.close()


@pytest.mark.asyncio
async def test_extract_content_missing_key_reconciled() -> None:
    """请求了但 API 静默丢弃的 key（跨 workspace）→ status=missing 补齐。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/extract-content").mock(
            return_value=httpx.Response(
                200,
                json=_envelope([{"file_key": "fk_mine", "content": "text"}]),
            )
        )
        results = await client.kb_files.extract_content(
            ["fk_foreign", "fk_mine"]
        )

        assert [(r.file_key, r.status.value) for r in results] == [
            ("fk_foreign", "missing"),
            ("fk_mine", "ok"),
        ]
        assert results[0].content == ""
        assert [r.reason for r in results] == [None, None]
    await client.close()


@pytest.mark.asyncio
async def test_extract_content_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_files.extract_content([])
    await client.close()


@pytest.mark.asyncio
async def test_extract_content_rejects_too_many() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_files.extract_content([f"fk_{i}" for i in range(21)])
    await client.close()


# --------------------------------------------------------------------------
# upload_to_storage helper
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_to_storage_put() -> None:
    payload = b"hello world"
    upload = UploadInstruction.model_validate(
        _upload_instruction(url=f"{STORAGE_URL}/put-target")
    )
    with respx.mock(base_url=STORAGE_URL) as router:
        route = router.put("/put-target").mock(return_value=httpx.Response(200))
        await upload_to_storage(payload, upload)

        request = route.calls.last.request
        assert request.method == "PUT"
        assert request.content == payload
        assert request.url.path == "/put-target"
        # 默认 headers 是空 dict，httpx 不会带额外 header
        assert "content-type" not in request.headers


@pytest.mark.asyncio
async def test_upload_to_storage_put_propagates_headers() -> None:
    upload = UploadInstruction.model_validate(
        _upload_instruction(
            url=f"{STORAGE_URL}/put-target",
            headers={"X-Custom": "abc"},
        )
    )
    with respx.mock(base_url=STORAGE_URL) as router:
        route = router.put("/put-target").mock(return_value=httpx.Response(200))
        await upload_to_storage(b"x", upload)

        assert route.calls.last.request.headers["X-Custom"] == "abc"


@pytest.mark.asyncio
async def test_upload_to_storage_post_multipart() -> None:
    upload = UploadInstruction.model_validate(
        _upload_instruction(
            method="POST",
            url=f"{STORAGE_URL}/post-target",
            form_fields={
                "OSSAccessKeyId": "AKID",
                "policy": "POL",
                "signature": "SIG",
                "key": "fk_xxx1",
                "x-oss-forbid-overwrite": "true",
            },
            file_field="file",
        )
    )
    with respx.mock(base_url=STORAGE_URL) as router:
        route = router.post("/post-target").mock(
            return_value=httpx.Response(204)
        )
        await upload_to_storage(b"file-bytes", upload)

        request = route.calls.last.request
        assert request.method == "POST"
        assert request.url.path == "/post-target"
        # multipart Content-Type
        ct = request.headers["content-type"]
        assert ct.startswith("multipart/form-data; boundary=")
        # body 应包含 form_fields 的值和文件二进制
        body = request.content
        assert b"AKID" in body
        assert b"POL" in body
        assert b"SIG" in body
        assert b"fk_xxx1" in body
        assert b'name="x-oss-forbid-overwrite"\r\n\r\ntrue' in body
        assert b"file-bytes" in body


@pytest.mark.asyncio
async def test_upload_to_storage_raises_on_http_error() -> None:
    upload = UploadInstruction.model_validate(
        _upload_instruction(url=f"{STORAGE_URL}/put-target")
    )
    with respx.mock(base_url=STORAGE_URL) as router:
        router.put("/put-target").mock(
            return_value=httpx.Response(403, text="forbidden")
        )
        with pytest.raises(httpx.HTTPStatusError):
            await upload_to_storage(b"x", upload)


@pytest.mark.asyncio
async def test_upload_to_storage_reuses_client() -> None:
    """传 http_client 时不创建临时 client（外部负责关闭）。"""
    upload = UploadInstruction.model_validate(
        _upload_instruction(url=f"{STORAGE_URL}/put-target")
    )
    own_client = httpx.AsyncClient(trust_env=False)
    try:
        with respx.mock(base_url=STORAGE_URL) as router:
            route = router.put("/put-target").mock(
                return_value=httpx.Response(200)
            )
            await upload_to_storage(b"x", upload, http_client=own_client)
            assert route.calls.last.request.content == b"x"
        # client 仍可用
        assert not own_client.is_closed
    finally:
        await own_client.aclose()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_file_too_large_raises() -> None:
    """4035 = file_too_large."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/upload-credentials").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4035, "message": "file_too_large", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_files.upload_credentials(
                [FileUploadSpec(file_name="big.bin", file_size=200 * 1024 * 1024)]
            )
        assert exc.value.code == 4035
    await client.close()


@pytest.mark.asyncio
async def test_file_already_exists_raises() -> None:
    """4034 = file_already_exists."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/confirm").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4034,
                    "message": "file_already_exists",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_files.confirm(
                [
                    FileConfirmSpec(
                        file_key="fk_dup",
                        file_name="report.pdf",
                        file_size=102400,
                    )
                ]
            )
        assert exc.value.code == 4034
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "message", "keys"),
    [
        (4041, "file_not_found", ["fk_xxx1"]),
        (4035, "file_too_large", ["fk_xxx2"]),
    ],
)
async def test_confirm_storage_check_rejects_whole_batch(
    code, message, keys
) -> None:
    """confirm 前 emoo 核对存储真实文件：失败整批拒收，data.file_keys 带出问题 key。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/confirm").mock(
            return_value=httpx.Response(
                200,
                json={"code": code, "message": message, "data": {"file_keys": keys}},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_files.confirm(
                [
                    FileConfirmSpec(file_key="fk_xxx1", file_name="a.pdf", file_size=10),
                    FileConfirmSpec(file_key="fk_xxx2", file_name="b.pdf", file_size=10),
                ]
            )
        assert exc.value.code == code
        assert exc.value.data == {"file_keys": keys}
    await client.close()


@pytest.mark.asyncio
async def test_http_400_validation_error_raises() -> None:
    """DRF 字段校验失败是 HTTP 400 + body.code=400 validation_error（不再是 4015）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/upload-credentials").mock(
            return_value=httpx.Response(
                400,
                json={"code": 400, "message": "validation_error", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_files.upload_credentials(
                [FileUploadSpec(file_name="empty.txt", file_size=0)]
            )
        assert (exc.value.code, exc.value.status_code, exc.value.message) == (
            400,
            400,
            "validation_error",
        )
    await client.close()


@pytest.mark.asyncio
async def test_file_not_found_raises() -> None:
    """4041 = file_not_found."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/data/files/download-url").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4041, "message": "file_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_files.download_url("fk_missing")
        assert exc.value.code == 4041
    await client.close()


@pytest.mark.asyncio
async def test_http_401_raises() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/files/upload-credentials").mock(
            return_value=httpx.Response(
                401,
                json={
                    "code": 4084,
                    "message": "invalid_open_api_user_id",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_files.upload_credentials(
                [FileUploadSpec(file_name="x", file_size=1)]
            )
        assert exc.value.status_code == 401
    await client.close()


@pytest.mark.parametrize("method", ["PUT", "POST"])
@pytest.mark.parametrize("reuse", [False, True])
async def test_storage_timeouts_are_request_local(method, reuse):
    from emoo.kb_files.client import upload_timeout

    upload = UploadInstruction.model_validate(
        _upload_instruction(method=method, url=f"{STORAGE_URL}/large")
    )
    expected = dict(connect=10.0, pool=10.0, read=120.0, write=300.0)
    assert upload_timeout().as_dict() == expected
    async with httpx.AsyncClient(timeout=5) as shared, respx.mock() as router:
        route = router.request(method, upload.url).respond(200)
        await upload_to_storage(b"data", upload, http_client=shared if reuse else None)
        assert route.calls.last.request.extensions["timeout"] == expected
        assert shared.timeout == httpx.Timeout(5)
        assert not shared.is_closed


async def test_signed_storage_query_sent_but_not_logged(monkeypatch, caplog):
    import logging
    from emoo.kb_files import storage_client

    async def receive(self, request):
        assert request.url.params["sig"] == "private-signature"
        return httpx.Response(403)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", receive)
    caplog.set_level(logging.INFO, logger="httpx")
    async with storage_client() as client:
        response = await client.get("https://storage.test/file?sig=private-signature")
        with pytest.raises(httpx.HTTPStatusError) as error:
            response.raise_for_status()
    assert "private-signature" not in caplog.text
    assert "private-signature" not in str(error.value)


async def test_parse_timeout_is_local_to_the_request():
    client = _client()
    try:
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post("/open-api/v1/data/files/extract-content").respond(json=_envelope([]))
            await client.kb_files.extract_content(["large"], timeout=300)
            await client.kb_files.extract_content(["normal"])
            first, second = [call.request for call in route.calls]
            assert first.extensions["timeout"]["read"] == 300
            assert second.extensions["timeout"]["read"] == 30
            assert first.headers["Emoo-User-Id"] == DEFAULT_USER_ID
            assert json.loads(first.content) == {"file_keys": ["large"]}
    finally:
        await client.close()


async def test_reject_incomplete_upload_and_wrong_confirmation():
    client = _client()
    info = dict(file_name="report.pdf", file_size=123)
    try:
        with respx.mock(base_url=BASE_URL) as router:
            router.post("/open-api/v1/data/files/upload-credentials").respond(json=_envelope([]))
            with pytest.raises(EmooError, match="上传凭证"):
                await client.kb_files.upload_credentials([info])
            router.post("/open-api/v1/data/files/confirm").respond(
                json=_envelope([dict(file_key="other", url=STORAGE_URL)])
            )
            with pytest.raises(EmooError, match="确认结果"):
                await client.kb_files.confirm([dict(file_key="requested", **info)])
    finally:
        await client.close()
