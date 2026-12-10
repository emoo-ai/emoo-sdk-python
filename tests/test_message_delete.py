"""消息删除 v2.3.0：单条删除、真实批量、逐项字段错误与整批失败。"""

import asyncio

import httpx
import pytest
import respx
from pydantic import ValidationError

from emoo import EmooError
from emoo.messages import (
    BatchDeleteResult,
    DeleteMessageRequest,
    DeleteResult,
    MessagesAPI,
)
from tests.helpers import (
    BASE_URL,
    DEFAULT_USER_ID,
    body_of,
    envelope,
    make_emoo,
)

MESSAGE_PATH = "/open-api/v1/message"
BATCH_PATH = f"{MESSAGE_PATH}/batch"
TARGET = {"thread_key": "oa:design-8821", "emoo_user_id": "ou_assignee"}


@pytest.fixture
async def client():
    emoo = make_emoo()
    try:
        yield emoo
    finally:
        await emoo.close()


@pytest.mark.parametrize("deleted_count", [0, 1])
async def test_delete_json_body_and_idempotent_result(client, deleted_count):
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(MESSAGE_PATH).mock(return_value=httpx.Response(
            200, json=envelope({**TARGET, "deleted_count": deleted_count}),
        ))
        result = await client.messages.delete(**TARGET)

        assert isinstance(result, DeleteResult)
        assert result.model_dump() == {**TARGET, "deleted_count": deleted_count}
        assert body_of(route) == TARGET
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert route.calls.last.request.headers["Authorization"] == "Bearer tok_fixed"


@pytest.mark.parametrize("field,value", [
    ("thread_key", None), ("thread_key", ""), ("thread_key", " \n"),
    ("thread_key", "x" * 129), ("thread_key", 123),
    ("emoo_user_id", None), ("emoo_user_id", ""), ("emoo_user_id", "\t"),
    ("emoo_user_id", "x" * 101), ("emoo_user_id", 123),
])
async def test_delete_rejects_invalid_target_before_http(client, field, value):
    with respx.mock(base_url=BASE_URL) as router:
        with pytest.raises(ValidationError):
            await client.messages.delete(**{**TARGET, field: value})
        assert router.calls.call_count == 0


async def test_delete_accepts_maximum_field_lengths(client):
    target = {"thread_key": "x" * 128, "emoo_user_id": "u" * 100}
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(MESSAGE_PATH).mock(return_value=httpx.Response(
            200, json=envelope({**target, "deleted_count": 1}),
        ))
        await client.messages.delete(**target)
        assert body_of(route) == target


async def test_delete_requires_explicit_recipient_even_with_bound_user(client):
    with respx.mock(base_url=BASE_URL) as router:
        with pytest.raises(TypeError):
            await client.messages.delete(thread_key=TARGET["thread_key"])
        assert router.calls.call_count == 0


@pytest.mark.parametrize("status_code,code", [
    (200, 4012), (200, 4006), (400, 400), (401, 4084), (403, 4042), (429, 4154),
])
async def test_delete_propagates_emoo_errors(client, status_code, code):
    details = {"retry_after": 12} if code == 4154 else {"reason": "invalid_target"}
    with respx.mock(base_url=BASE_URL) as router:
        router.delete(MESSAGE_PATH).mock(return_value=httpx.Response(
            status_code, json={"code": code, "message": "delete_failed", "data": details},
        ))
        with pytest.raises(EmooError) as caught:
            await client.messages.delete(**TARGET)
        assert caught.value.code == code
        assert caught.value.status_code == status_code
        assert caught.value.data == details


async def test_batch_delete_order_and_duplicate_idempotent_success(client):
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": 2, "failure_count": 0,
            "results": [
                {"index": 0, "code": 200, "message": "success", "data": {**TARGET, "deleted_count": 1}},
                {"index": 1, "code": 200, "message": "success", "data": {**TARGET, "deleted_count": 0}},
            ],
        })))
        result = await client.messages.batch_delete([DeleteMessageRequest(**TARGET), TARGET])

        assert isinstance(result, BatchDeleteResult)
        assert router.calls.call_count == route.call_count == 1
        assert body_of(route) == {"messages": [TARGET, TARGET]}
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert route.calls.last.request.headers["Authorization"] == "Bearer tok_fixed"
        assert [item.index for item in result.results] == [0, 1]
        assert all(item.ok for item in result.results)
        assert all(isinstance(item.data, DeleteResult) for item in result.results)
        assert [item.deleted_count for item in result.results] == [1, 0]
        assert (result.success_count, result.failure_count, result.deleted_count) == (2, 0, 1)
        assert result.model_dump()["success_count"] == 2
        assert result.model_dump()["failure_count"] == 0


async def test_batch_delete_partial_field_and_business_errors(client):
    targets = [
        TARGET,
        {**TARGET, "emoo_user_id": "ou_missing"},
        {"emoo_user_id": "ou_no_key"},
        TARGET,
    ]
    field_error = {"thread_key": ["This field is required."]}
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": 2, "failure_count": 2,
            "results": [
                {"index": 0, "code": 200, "message": "success", "data": {**TARGET, "deleted_count": 1}},
                {"index": 1, "code": 4012, "message": "data_not_found", "data": {"emoo_user_id": "ou_missing"}},
                {"index": 2, "code": 400, "message": "validation_error", "data": field_error},
                {"index": 3, "code": 200, "message": "success", "data": {**TARGET, "deleted_count": 0}},
            ],
        })))
        result = await client.messages.batch_delete(targets)

        assert router.calls.call_count == route.call_count == 1
        assert body_of(route) == {"messages": targets}
        assert [item.index for item in result.results] == list(range(4))
        assert [item.emoo_user_id for item in result.results] == [t["emoo_user_id"] for t in targets]
        assert [item.ok for item in result.results] == [True, False, False, True]
        assert [item.deleted_count for item in result.results] == [1, None, None, 0]
        assert (result.success_count, result.failure_count, result.deleted_count) == (2, 2, 1)
        assert result.results[1].code == 4012 and result.results[1].status_code == 200
        assert result.results[2].code == 400 and result.results[2].status_code == 200
        assert result.results[2].thread_key is None
        assert result.results[2].data == field_error


async def test_batch_delete_preserves_failure_details_that_resemble_success_data(client):
    details = {**TARGET, "deleted_count": 1, "reason": "delete_failed"}
    with respx.mock(base_url=BASE_URL) as router:
        router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": 0, "failure_count": 1,
            "results": [{"index": 0, "code": 4015, "message": "invalid_params", "data": details}],
        })))
        result = await client.messages.batch_delete([TARGET])
        assert result.results[0].data == details
        assert not result.results[0].ok
        assert result.results[0].deleted_count is None
        assert result.deleted_count == 0


@pytest.mark.parametrize("invalid", [
    {"thread_key": "valid_key"},
    {**TARGET, "thread_key": " "},
    {**TARGET, "thread_key": None},
    {**TARGET, "thread_key": 123},
    {**TARGET, "emoo_user_id": "u" * 101},
])
async def test_batch_delete_forwards_field_errors_to_server(client, invalid):
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": 0, "failure_count": 1,
            "results": [{"index": 0, "code": 400, "message": "validation_error", "data": None}],
        })))
        result = await client.messages.batch_delete([invalid])
        assert body_of(route) == {"messages": [invalid]}
        assert result.failure_count == 1
        assert result.results[0].data is None
        assert result.results[0].thread_key == invalid.get("thread_key")
        assert result.results[0].emoo_user_id == invalid.get("emoo_user_id")


@pytest.mark.parametrize("messages", [
    [], [TARGET] * 51, [TARGET, None], [TARGET, "not an object"],
    None, TARGET, "not an array",
])
async def test_batch_delete_rejects_invalid_structure_before_http(client, messages):
    with respx.mock(base_url=BASE_URL) as router:
        with pytest.raises(ValueError):
            await client.messages.batch_delete(messages)
        assert router.calls.call_count == 0


async def test_batch_delete_leaves_mutated_dto_fields_to_server(client):
    invalid = DeleteMessageRequest(**TARGET)
    invalid.thread_key = ""
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": 0, "failure_count": 1,
            "results": [{"index": 0, "code": 400, "message": "validation_error", "data": None}],
        })))
        result = await client.messages.batch_delete([invalid])
        assert body_of(route) == {"messages": [invalid.model_dump()]}
        assert not result.results[0].ok


@pytest.mark.parametrize("size", [1, 50])
async def test_batch_delete_boundary_sizes_use_one_request(client, size):
    targets = [{**TARGET, "emoo_user_id": f"ou_{i}"} for i in range(size)]
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": size, "failure_count": 0,
            "results": [
                {"index": i, "code": 200, "message": "success", "data": {**target, "deleted_count": 1}}
                for i, target in enumerate(targets)
            ],
        })))
        result = await client.messages.batch_delete(targets)
        assert router.calls.call_count == route.call_count == 1
        assert body_of(route) == {"messages": targets}
        assert result.success_count == result.deleted_count == size


@pytest.mark.parametrize("status_code,code", [(400, 400), (401, 4084), (403, 4042), (429, 4154)])
async def test_batch_delete_whole_request_errors_propagate(client, status_code, code):
    details = {"retry_after": 12, "limit": 300} if code == 4154 else {"reason": "batch_failed"}
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(return_value=httpx.Response(
            status_code, json={"code": code, "message": "batch_failed", "data": details},
        ))
        with pytest.raises(EmooError) as caught:
            await client.messages.batch_delete([TARGET, TARGET])
        assert caught.value.code == code
        assert caught.value.status_code == status_code
        assert caught.value.data == details
        assert router.calls.call_count == route.call_count == 1


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
async def test_batch_delete_network_failure_propagates_without_fallback(client, error):
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(side_effect=error("connection failed"))
        with pytest.raises(error):
            await client.messages.batch_delete([TARGET, TARGET])
        assert router.calls.call_count == route.call_count == 1


async def test_batch_delete_does_not_hide_response_contract_drift(client):
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": 1, "failure_count": 0,
            "results": [{"index": 0, "code": 200, "message": "success", "data": {**TARGET, "deleted_count": 2}}],
        })))
        with pytest.raises(ValidationError):
            await client.messages.batch_delete([TARGET])
        assert route.call_count == 1


@pytest.mark.parametrize("data", [
    {"results": []},
    {"success_count": 0, "failure_count": 0, "results": [
        {"index": 0, "code": 200, "message": "success", "data": {**TARGET, "deleted_count": 1}},
    ]},
])
async def test_batch_delete_rejects_missing_or_inconsistent_server_counts(client, data):
    with respx.mock(base_url=BASE_URL) as router:
        router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope(data)))
        with pytest.raises(ValidationError):
            await client.messages.batch_delete([TARGET])


@pytest.mark.parametrize("indices", [[0], [1, 0], [0, 0]])
async def test_batch_delete_rejects_incomplete_or_misaligned_result_indices(client, indices):
    with respx.mock(base_url=BASE_URL) as router:
        router.delete(BATCH_PATH).mock(return_value=httpx.Response(200, json=envelope({
            "success_count": len(indices), "failure_count": 0,
            "results": [
                {"index": i, "code": 200, "message": "success", "data": {**TARGET, "deleted_count": 1}}
                for i in indices
            ],
        })))
        with pytest.raises(ValueError, match="indices must match request order"):
            await client.messages.batch_delete([TARGET, TARGET])


async def test_batch_delete_propagates_cancellation():
    async def cancelled_request(*args, **kwargs):
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await MessagesAPI(cancelled_request).batch_delete([TARGET])
