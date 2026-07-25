from typing import Literal, TypedDict

from pydantic import BaseModel


class GraphState(TypedDict):
    """State ที่ไหลผ่านทั้ง 4 node ใน LangGraph (fetch -> classify -> label -> reply_check)"""

    emails: list[dict]
    classifications: list[dict]
    fetched: int
    classified: int
    labeled: int
    replied_updated: int


class EmailClassification(BaseModel):
    """Structured output ที่ Claude ต้องคืนกลับมาต่ออีเมล 1 ฉบับ

    ค่าที่เลือกได้ต้องตรงกับ config.CATEGORIES / config.PRIORITIES เสมอ
    """

    category: Literal["Customer", "Internal", "Vendor", "Meeting", "Spam"]
    priority: Literal["Urgent", "Normal", "Low"]
    reason: str


class SyncResponse(BaseModel):
    """Response body ของ POST /sync"""

    fetched: int
    classified: int
    labeled: int
    replied_updated: int


class EmailRecord(BaseModel):
    """1 แถวในรายการอีเมลที่แสดงบน dashboard"""

    message_id: str
    thread_id: str
    sender: str
    subject: str
    snippet: str
    date: str
    category: str
    priority: str
    reason: str
    status: Literal["pending", "replied", "no_reply_needed"]


class EmailListResponse(BaseModel):
    """Response body ของ GET /emails"""

    emails: list[EmailRecord]


class PendingCountsResponse(BaseModel):
    """Response body ของ GET /stats — จำนวนอีเมลที่สถานะยัง pending แยกตาม priority (ต้องตรงกับ config.PRIORITIES)"""

    urgent: int
    normal: int
    low: int


class StatusUpdateRequest(BaseModel):
    """Body ของ POST /emails/{message_id}/status — เปลี่ยนสถานะ workflow ใน dashboard เท่านั้น ไม่แตะ Gmail จริง"""

    status: Literal["pending", "replied", "no_reply_needed"]


class BulkStatusUpdateRequest(BaseModel):
    """Body ของ POST /emails/bulk-status — เปลี่ยนสถานะหลายฉบับพร้อมกัน"""

    message_ids: list[str]
    status: Literal["pending", "replied", "no_reply_needed"]
