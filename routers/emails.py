from fastapi import APIRouter, Query
from fastapi.responses import RedirectResponse

from models.schemas import (
    BulkStatusUpdateRequest,
    EmailListResponse,
    EmailRecord,
    PendingCountsResponse,
    StatusUpdateRequest,
    SyncResponse,
)
from services import gmail_client, store
from services.agents import EMPTY_STATE, build_graph

router = APIRouter(tags=["emails"])

_graph = build_graph()

# ต้องตรงกับพอร์ตที่รัน uvicorn จริง (uvicorn api:app --port 8000) — Desktop app OAuth client อนุญาต localhost ทุกพอร์ตอยู่แล้ว
_REDIRECT_URI = "http://localhost:8000/oauth2callback"


@router.get("/login")
def login() -> RedirectResponse:
    return RedirectResponse(gmail_client.get_login_url(_REDIRECT_URI))


@router.get("/oauth2callback")
def oauth2callback(code: str) -> RedirectResponse:
    gmail_client.handle_oauth_callback(_REDIRECT_URI, code)
    return RedirectResponse("/")


@router.get("/auth/status")
def auth_status() -> dict:
    return {"logged_in": gmail_client.is_logged_in()}


@router.post("/sync", response_model=SyncResponse)
def sync() -> SyncResponse:
    result = _graph.invoke(EMPTY_STATE)
    return SyncResponse(
        fetched=result["fetched"],
        classified=result["classified"],
        labeled=result["labeled"],
        replied_updated=result["replied_updated"],
    )


@router.get("/emails", response_model=EmailListResponse)
def list_emails(category: str | None = Query(default=None)) -> EmailListResponse:
    records = store.get_all(category=category)
    return EmailListResponse(emails=[EmailRecord(**record) for record in records])


@router.get("/stats", response_model=PendingCountsResponse)
def stats() -> PendingCountsResponse:
    counts = store.get_pending_counts()
    return PendingCountsResponse(urgent=counts["Urgent"], normal=counts["Normal"], low=counts["Low"])


@router.post("/emails/{message_id}/status")
def update_status(message_id: str, body: StatusUpdateRequest) -> dict:
    """เปลี่ยนสถานะ workflow ของอีเมล 1 ฉบับจาก dashboard เท่านั้น — ไม่แตะ Gmail จริง"""
    store.set_status(message_id, body.status)
    return {"message_id": message_id, "status": body.status}


@router.post("/emails/bulk-status")
def update_status_bulk(body: BulkStatusUpdateRequest) -> dict:
    """เปลี่ยนสถานะหลายฉบับพร้อมกันจาก dashboard — ไม่แตะ Gmail จริง"""
    store.set_status_bulk(body.message_ids, body.status)
    return {"message_ids": body.message_ids, "status": body.status}
