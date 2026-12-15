"""凭据仍参与请求序列化，但不应随模型或校验异常的文本输出。"""

import json

import pytest
from pydantic import ValidationError

from emoo.agents import CozeConfig, DifyConfig, TimusConfig, WebhookConfig
from emoo.chats import ChatHistoryPage, ChatMessage, RefFileInfo, ToolCall
from emoo.kb_files import DownloadUrlResult, FileConfirmResult, UploadCredentialsResult, UploadInstruction


MARKER = "test-secret"
URL = f"https://example.test/file?sig={MARKER}"
MESSAGE = dict(ref_files=[dict(url=URL)], results=[dict(type="file", file_token=MARKER)])
UPLOAD = dict(method="POST", url=URL, headers={"Authorization": MARKER},
              form_fields={"Signature": MARKER}, file_field="file")


@pytest.mark.parametrize("model, data", [
    (WebhookConfig, dict(webhook_url=URL, bearer_token=MARKER,
                         custom_headers=[{"value": MARKER}], approval_callback_url=URL)),
    (DifyConfig, dict(base_url=URL, api_key=MARKER, file_upload_method="upload")),
    (CozeConfig, dict(base_url=URL, access_token=MARKER, bot_id="bot", file_extract_method="text")),
    (TimusConfig, dict(base_url=URL, access_token=MARKER, agentCode="agent")),
    (UploadInstruction, UPLOAD),
    (UploadCredentialsResult, dict(file_key="key", file_name="a.txt", file_size=1,
                                   mime_type="text/plain", upload=UPLOAD)),
    (FileConfirmResult, dict(file_key="key", url=URL)),
    (DownloadUrlResult, dict(url=URL)),
    (RefFileInfo, dict(url=URL)),
    (ChatMessage, MESSAGE),
    (ChatHistoryPage, dict(total=1, page_size=1, current_page=1, total_pages=1,
                           results=[[MESSAGE]])),
    (ToolCall, dict(result={"file_token": MARKER})),
    (ToolCall, dict(result=f"legacy: {URL}")),
])
def test_credentials_hidden_in_display_only(model, data):
    value = model.model_validate(data)
    assert MARKER not in str(value)
    assert MARKER not in repr(value)
    assert value.model_dump(exclude_unset=True) == data
    assert json.loads(value.model_dump_json(exclude_unset=True)) == data


@pytest.mark.parametrize("model, data", [
    (WebhookConfig, dict(bearer_token=MARKER)),
    (DifyConfig, dict(api_key=MARKER)),
    (CozeConfig, dict(access_token=MARKER)),
    (TimusConfig, dict(access_token=MARKER)),
    (UploadInstruction, dict(url=MARKER)),
    (UploadCredentialsResult, dict(upload=dict(url=MARKER))),
    (FileConfirmResult, dict(url=MARKER)),
    (DownloadUrlResult, dict(url=[MARKER])),
    (RefFileInfo, dict(url=[MARKER])),
    (ChatMessage, dict(results=[MARKER])),
    (ChatHistoryPage, dict(total=1, page_size=1, current_page=1, total_pages=1,
                           results=[[dict(ref_files=[dict(url=[MARKER])])]])),
    (ToolCall, dict(result=[MARKER])),
])
def test_validation_error_text_omits_input(model, data):
    with pytest.raises(ValidationError) as exc:
        model.model_validate(data)
    assert MARKER not in str(exc.value)
    assert MARKER not in repr(exc.value)
