"""随包提供公开契约，按 operationId 查询，避免拼接任意 URL。"""

import json
import re
from copy import deepcopy
from functools import cache
from pathlib import Path

from ._base import segment


# 开发助手用 operationId 找到 Python 入口。换令牌由客户端自动完成。
_METHODS = {
    "createAgent": ["agents.create"],
    "listAgents": ["agents.list"],
    "retrieveAgent": ["agents.retrieve"],
    "partialUpdateAgent": ["agents.update"],
    "destroyAgent": ["agents.delete"],
    "pinAgent": ["agents.pin"],
    "listAppNavigations": ["app_navigation.list"],
    "getAppNavigation": ["app_navigation.get"],
    "createAppNavigation": ["app_navigation.create"],
    "updateAppNavigation": ["app_navigation.update"],
    "deleteAppNavigation": ["app_navigation.delete"],
    "updateAppNavigationOrder": ["app_navigation.reorder"],
    "listApps": ["apps.list_apps"],
    "listDocGroups": ["apps.list_doc_groups"],
    "generateToken": [],
    "listChats": ["chats.list"],
    "createChat": ["chats.create"],
    "createChatTask": ["chats.create_task"],
    "getChatMessage": ["chats.get_message"],
    "streamChatMessage": ["chats.stream_message_events"],
    "addChatMessage": ["chats.send_message", "chats.stream_message"],
    "addAgentMessage": ["chats.add_agent_message"],
    "getChatMessages": ["chats.history"],
    "updateChat": ["chats.rename"],
    "deleteChat": ["chats.delete"],
    "batchDeleteChats": ["chats.batch_delete"],
    "stopGeneration": ["chats.stop_generation"],
    "feedbackMessage": ["chats.set_feedback"],
    "getMessageToolCalls": ["chats.tool_calls"],
    "queryApprovalOptions": ["chats.query_approval_options"],
    "decideApproval": ["chats.decide_approval"],
    "reviseApproval": ["chats.revise_approval"],
    "downloadGeneratedFile": ["chats.download_generated_file"],
    "listWsUsers": ["ws_users.list"],
    "listWsUserFields": ["ws_users.fields"],
    "createWsUsers": ["ws_users.create"],
    "removeWsUsers": ["ws_users.remove"],
    "enableWsUsers": ["ws_users.enable"],
    "disableWsUsers": ["ws_users.disable"],
    "setWsUserAdmin": ["ws_users.set_admin"],
    "resetWsUserPassword": ["ws_users.reset_password"],
    "batchResetWsUserPasswords": ["ws_users.batch_reset_password"],
    "updateWsUsers": ["ws_users.update"],
    "getCurrentUser": ["ws_users.me"],
    "batchGetWsUsers": ["ws_users.batch_get"],
    "listWsGroups": ["ws_groups.list"],
    "createWsGroup": ["ws_groups.create"],
    "batchGetWsGroups": ["ws_groups.batch_get"],
    "batchCreateWsGroups": ["ws_groups.batch_create"],
    "batchUpdateWsGroups": ["ws_groups.batch_update"],
    "batchDeleteWsGroups": ["ws_groups.batch_delete"],
    "batchRemoveWsGroupMembers": ["ws_groups.batch_remove_members"],
    "partialUpdateWsGroup": ["ws_groups.update"],
    "destroyWsGroup": ["ws_groups.delete"],
    "listWsGroupMembers": ["ws_groups.list_members"],
    "addWsGroupMembers": ["ws_groups.add_members"],
    "removeWsGroupMember": ["ws_groups.remove_member"],
    "createKbFile": ["kb_docs.register"],
    "deleteKbFile": ["kb_docs.delete"],
    "createKbFileBatch": ["kb_docs.register_batch"],
    "replaceKbFile": ["kb_docs.replace_file"],
    "updateKbFile": ["kb_docs.update"],
    "getKbFilePermission": ["kb_docs.get_permission"],
    "setKbFilePermission": ["kb_docs.set_permission"],
    "getUploadCredentials": ["kb_files.upload_credentials"],
    "confirmFileUpload": ["kb_files.confirm"],
    "getFileDownloadUrl": ["kb_files.download_url"],
    "extractFileContent": ["kb_files.extract_content"],
    "createFolder": ["kb_folders.create"],
    "updateFolder": ["kb_folders.update"],
    "deleteFolder": ["kb_folders.delete"],
    "listFolderItems": ["kb_folders.list_items"],
    "createTable": ["kb_tables.create"],
    "listTables": ["kb_tables.list"],
    "updateTable": ["kb_tables.update"],
    "deleteTable": ["kb_tables.delete"],
    "getTable": ["kb_tables.get"],
    "reorderColumns": ["kb_columns.reorder"],
    "addColumn": ["kb_columns.add"],
    "updateColumn": ["kb_columns.update"],
    "deleteColumn": ["kb_columns.delete"],
    "listPermissionStrategies": ["kb_table_permissions.list"],
    "createPermissionStrategy": ["kb_table_permissions.create"],
    "updatePermissionStrategy": ["kb_table_permissions.update"],
    "deletePermissionStrategy": ["kb_table_permissions.delete"],
    "insertRecords": ["kb_table_records.insert"],
    "updateRecord": ["kb_table_records.update"],
    "deleteRecords": ["kb_table_records.delete"],
    "listRecords": ["kb_table_records.list", "kb_table_records.list_all"],
    "batchUpdateRecords": ["kb_table_records.batch_update"],
    "searchDocs": ["search.search"],
    "aggregateData": ["search.aggregate"],
    "getDocDetail": ["search.get_doc"],
    "getSearchFilterCandidates": ["search.filter_candidates"],
    "listDataByCursor": ["search.list_by_cursor"],
    "createShortcut": ["shortcuts.create"],
    "listShortcuts": ["shortcuts.list"],
    "updateShortcut": ["shortcuts.update"],
    "deleteShortcut": ["shortcuts.delete"],
    "updateShortcutOrder": ["shortcuts.reorder"],
    "createWorkItem": ["work_items.create"],
    "listWorkItems": ["work_items.list"],
    "getWorkItemDetail": ["work_items.get"],
    "updateWorkItem": ["work_items.update"],
    "deleteWorkItem": ["work_items.delete"],
    "createWorkItemTag": ["work_items.create_tag"],
    "listWorkItemTags": ["work_items.list_tags"],
    "updateWorkItemTag": ["work_items.update_tag"],
    "deleteWorkItemTag": ["work_items.delete_tag"],
    "updateWorkItemTagOrder": ["work_items.reorder_tags"],
    "pushMessage": ["messages.push_agent", "messages.push_normal", "todos.send"],
    "deleteMessage": ["messages.delete", "todos.delete"],
    "updateMessageStatus": ["todos.update_status", "todos.resolve", "todos.reopen"],
    "batchPushMessage": ["messages.batch_push"],
    "batchDeleteMessage": ["messages.batch_delete"],
    "queryMessageStatus": ["todos.query_status", "todos.status"],
    "markWorkItemsRead": ["work_items.mark_read"],
    "getWorkItemStatistic": ["work_items.statistic"],
    "sendWorkItemDirect": ["work_items.send"],
    "listSentBatches": ["work_items.list_sent"],
    "deleteSentBatches": ["work_items.delete_sent"],
    "listSentRecipients": ["work_items.list_sent_recipients"],
    "withdrawSentBatch": ["work_items.withdraw_sent"],
    "trackSentBatch": ["work_items.track_sent"],
    "getWorkspace": ["workspace.get"],
    "getSsoAppBinding": ["sso_apps.get"],
    "provisionSsoApp": ["sso_apps.provision"],
    "getWecomStatus": ["wecom.status"],
    "resolveWecomMembers": ["wecom.resolve_members"],
    "listWecomDepartments": ["wecom.list_departments"],
    "listWecomMembers": ["wecom.list_members"],
    "createWecomGroupChat": ["wecom.create_group_chat"],
    "getWecomGroupChat": ["wecom.get_group_chat"],
    "updateWecomGroupChat": ["wecom.update_group_chat"],
    "clearWecomGroupChatMembers": ["wecom.clear_group_chat_members"],
    "sendWecomGroupChatMessage": ["wecom.send_message"],
}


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
    # OpenAPI 路径级参数由所有操作继承。同名且位置相同的操作级参数优先。
    def key(param):
        if "$ref" in param:
            param = doc["components"]["parameters"][param["$ref"].split("/")[-1]]
        return param["in"], param["name"]

    shared = doc["paths"][path].get("parameters", [])
    if shared:
        params = {key(p): p for p in [*shared, *op.get("parameters", [])]}
        op = dict(op, parameters=list(params.values()))
    result = {"method": method, "path": path, "operation": op, "components": {},
              "python_methods": _METHODS.get(name, [])}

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
    # security 按名称引用认证方案，转成组件引用后复用上面的递归收集逻辑。
    schemes = doc.get("components", {}).get("securitySchemes", {})
    for requirement in op.get("security", []):
        for scheme in requirement:
            if scheme in schemes:
                visit({"$ref": f"#/components/securitySchemes/{scheme}"})
    result = deepcopy(result)
    schemas = result["components"].get("schemas", {})
    # 旧文档可能只保存了部分元数据。仅补充响应说明，换源请求仍需文件名和大小。
    if "KbFileExtra" in schemas:
        extra = schemas["KbFileExtra"]["properties"]
        for field in ("file_name", "file_size", "mime_type"):
            extra[field]["nullable"] = True
        extra["mime_type"]["description"] = "MIME 类型，可能为空字符串或 null。"
    if name == "updateKbFile":
        # 权限校验和实际移动都可能发现目录无效，业务码不同。
        folder = schemas["KbFileUpdateRequest"]["properties"]["folder_id"]
        folder["description"] = (
            "省略时保留原目录，null 表示移到根目录。目标目录不存在或不属于当前应用时，"
            "权限校验可返回 4205，写入时复查可返回 4012。"
        )
        response = result["operation"]["responses"]["200"]
        if "4205" not in response["description"]:
            response["description"] += "\n- 4205 base_folder_not_found（校验目标目录时未找到，data 可为 null）"
    if name == "listFolderItems":
        schemas["FolderItem"]["properties"]["file_size"]["description"] = (
            "文档的文件字节数，未知时可为 null。同名且大小相同的文件仍可能有不同内容。"
        )
    return result


def endpoint(name: str, path: dict) -> tuple[str, str]:
    if name not in _index():
        raise ValueError(f"未知操作 {name}，用 python -m emoo schema 查看")
    method, template, _, _ = _index()[name]
    keys = set(re.findall(r"\{(\w+)\}", template))
    if keys != path.keys():
        raise ValueError(f"{name} 的 path 参数应为 {sorted(keys)}")
    return method, "/open-api/v1" + template.format(**{k: segment(v) for k, v in path.items()})
