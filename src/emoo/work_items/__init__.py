"""emoo 工作项个人管理面（见 specs）。

re-export DTO 和 API class，caller 用 `from emoo.work_items import ...`；
根 client 挂在 `Emoo.work_items` 属性下。与 `messages`（推送面）共用
同一份工作项 swagger。
"""

from .client import WorkItemsAPI
from .types import (
    DirectSendResult,
    MarkReadResult,
    SentBatch,
    SentBatchPage,
    SentBatchRecipient,
    SentDeleteResult,
    SentRecipient,
    SentRecipients,
    TrackSentResult,
    WithdrawSentResult,
    WorkItemDetail,
    WorkItemStatistic,
)

__all__ = [
    "WorkItemsAPI",
    "WorkItemDetail",
    "MarkReadResult",
    "WorkItemStatistic",
    "DirectSendResult",
    "SentBatch",
    "SentBatchPage",
    "SentBatchRecipient",
    "SentRecipient",
    "SentRecipients",
    "WithdrawSentResult",
    "TrackSentResult",
    "SentDeleteResult",
]
