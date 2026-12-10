from __future__ import annotations

from ._base import segment

ROOT = "/open-api/v1/dev-gateway"


class DevGatewayAPI:
    """只暴露 v1 的固定端点，不接受 caller 指定请求路径或身份 header。"""

    def __init__(self, request_fn):
        self._request = request_fn

    async def capabilities(self) -> dict:
        return await self._request("GET", f"{ROOT}/capabilities")

    async def create_session(self, code: str, verifier: str, project_id: str) -> dict:
        return await self._request("POST", f"{ROOT}/sessions", json={
            "code": code, "code_verifier": verifier, "project_id": project_id,
        })

    async def session(self, session_id: str, token: str) -> dict:
        return await self._request("GET", f"{ROOT}/sessions/{segment(session_id)}",
                                   headers={"X-Emoo-Dev-Session": token})

    async def renew(self, session_id: str, token: str) -> dict:
        return await self._request("POST", f"{ROOT}/sessions/{segment(session_id)}/renew",
                                   headers={"X-Emoo-Dev-Session": token})

    async def revoke(self, session_id: str, token: str) -> None:
        await self._request("DELETE", f"{ROOT}/sessions/{segment(session_id)}",
                            headers={"X-Emoo-Dev-Session": token})

    async def register_agent(self, token: str, project_id: str, local_agent_key: str,
                             *, title: str, description: str | None, config: dict,
                             access: dict) -> dict:
        payload = {
            "dev_project_id": project_id, "dev_local_agent_key": local_agent_key,
            "title": title, "agent_type": "webhook",
            "config": config, "is_enabled": True, **access,
        }
        if description is not None:
            payload["description"] = description
        return await self._request("POST", "/open-api/v1/agents",
                                   headers={"X-Emoo-Dev-Session": token}, json=payload)
