"""EMOO 服务端 SDK。可选登录协议见 emoo.sso。"""

import os
from importlib.metadata import PackageNotFoundError, version
from typing import Any, Self

from ._base import EmooError
from ._http import Session
from .agents import AgentsAPI
from .app_navigation import AppNavigationAPI
from .apps import AppsAPI
from .catalog import describe, endpoint, operations
from .chats import ChatsAPI
from .contacts import GroupsAPI, UsersAPI
from .kb_docs import DocsAPI
from .kb_files import FilesAPI
from .kb_folders import FoldersAPI
from .kb_table_permissions import TablePermissionsAPI
from .kb_table_records import RecordsAPI
from .kb_tables import ColumnsAPI, TablesAPI
from .messages import MessagesAPI
from .search import SearchAPI
from .shortcuts import ShortcutsAPI
from .sso_apps import SsoAppsAPI
from .tasks import Knowledge, Todos
from .wecom import WecomAPI
from .work_items import WorkItemsAPI
from .workspace import WorkspaceAPI

try:
    __version__ = version("emoo-sdk")
except PackageNotFoundError:
    __version__ = "source"

__all__ = ["Emoo", "EmooError", "UserAPI", "OpenAPI", "Session", "operations", "describe", "__version__"]


def _identity(value: str) -> str:
    if not value or not value.isascii() or not value.isprintable() or value.strip() != value:
        raise ValueError("需要有效的 EMOO open_id")
    return value


class OpenAPI:
    """宿主适配入口。子类在每次请求时提供身份和传输，复用所有公开资源。"""

    def __init__(self):
        self.workspace = WorkspaceAPI(self._request)
        self.ws_users = UsersAPI(self._request)
        self.ws_groups = GroupsAPI(self._request)
        self.search = SearchAPI(self._request)
        self.kb_folders = FoldersAPI(self._request)
        self.kb_files = FilesAPI(self._request)
        self.kb_docs = DocsAPI(self._request)
        self.kb_tables = TablesAPI(self._request)
        self.kb_columns = ColumnsAPI(self._request)
        self.kb_table_records = RecordsAPI(self._request)
        self.kb_table_permissions = TablePermissionsAPI(self._request)
        self.messages = MessagesAPI(self._request)
        self.work_items = WorkItemsAPI(self._request)
        self.apps = AppsAPI(self._request)
        self.app_navigation = AppNavigationAPI(self._request)
        self.agents = AgentsAPI(self._request)
        self.shortcuts = ShortcutsAPI(self._request)
        self.wecom = WecomAPI(self._request)
        self.chats = ChatsAPI(self._request, self._request_stream)
        self.knowledge = Knowledge(self.kb_files, self.kb_docs)
        self.todos = Todos(self.messages, self._request)

    async def _request(self, method, path, **kwargs):
        raise NotImplementedError

    async def _request_stream(self, method, path, **kwargs):
        raise NotImplementedError

    async def call(self, operation: str, *, path: dict | None = None,
                   query: dict | None = None, body: Any = None) -> Any:
        """按契约的 operationId 调用，返回解包后的 data。DELETE 也支持 JSON。"""
        method, route = endpoint(operation, path or {})
        if operation == "generateToken":
            raise ValueError("SDK 自动获取凭证，无需手动取 token")
        if operation == "downloadGeneratedFile":
            return await self.chats.download_generated_file(**(query or {}))
        if operation == "streamChatMessage":
            raise ValueError("订阅对话消息请使用 chats.stream_message_events()")
        if operation == "addChatMessage":
            if body and body.get("stream"):
                raise ValueError("流式对话请使用 chats.stream_message()")
            body = dict(body or {}, stream=False)
        return await self._request(method, route, params=query, json=body)


class _API(OpenAPI):
    def __init__(self, session: Session, user_id: str | None):
        self._session = session
        self._user = user_id
        super().__init__()

    async def _request(self, method, path, **kwargs):
        return await self._session.request(method, path, self._user, **kwargs)

    async def _request_stream(self, method, path, **kwargs):
        return await self._session.send(method, path, self._user, stream=True, **kwargs)


class UserAPI(_API):
    """单次请求的用户视图。连接生命周期由根客户端管理。"""


class Emoo(_API):
    """每个部署和凭证创建一个客户端。同一事件循环内复用。"""

    def __init__(self, base_url: str, client_id: str | None = None,
                 client_secret: str | None = None, *, api_key: str | None = None,
                 user_id: str | None = None, timeout: float = 30):
        if user_id is not None:
            if api_key is not None:
                raise ValueError("API Key 已绑定用户")
            user_id = _identity(user_id)
        super().__init__(Session(base_url, client_id, client_secret, api_key, timeout), user_id)

    @property
    def sso_apps(self) -> SsoAppsAPI:
        if self._user or self._session.api_key:
            raise ValueError("SSO 开通需要未绑定用户的 OAuth 应用客户端")
        return SsoAppsAPI(self._request, self._session.base_url, self._session._id)

    @property
    def dev_gateway(self):
        if self._user or self._session.api_key:
            raise ValueError("开发网关请使用未绑定用户的 OAuth 应用客户端")
        return self._session.dev_gateway

    @classmethod
    def from_env(cls) -> Self:
        """显式指定部署，避免将私有化凭证意外发送到其他环境。"""
        return cls(os.environ["EMOO_BASE_URL"], os.getenv("EMOO_CLIENT_ID") or None,
                   os.getenv("EMOO_CLIENT_SECRET") or None, api_key=os.getenv("EMOO_API_KEY") or None)

    def as_user(self, open_id: str) -> UserAPI:
        """仅限可信服务。身份必须来自已验证的会话或受信的后台映射。"""
        if self._session.api_key or self._user:
            raise ValueError("已绑定用户，无法切换身份")
        return UserAPI(self._session, _identity(open_id))

    async def close(self) -> None:
        await self._session.close()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()
