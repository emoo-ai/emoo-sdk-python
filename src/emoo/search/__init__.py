"""emoo 搜索能力（见 specs）。

re-export DTO 和 API class；`SearchAPI` 挂在 `Emoo.search`。
"""

from .client import SearchAPI
from .types import (
    AuthorCandidate,
    CursorListResult,
    DocGroupBrief,
    DocGroupCandidate,
    DocInfo,
    FilterCandidates,
    FilterCondition,
    KbDocDetail,
    KbDocFileExtra,
    SearchResult,
    WsAppBrief,
    WsAppCandidate,
    WsAppUser,
)

__all__ = [
    "SearchAPI",
    "FilterCondition",
    "DocGroupBrief",
    "WsAppBrief",
    "DocInfo",
    "SearchResult",
    "CursorListResult",
    "KbDocFileExtra",
    "KbDocDetail",
    "AuthorCandidate",
    "DocGroupCandidate",
    "WsAppCandidate",
    "WsAppUser",
    "FilterCandidates",
]
