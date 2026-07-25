"""Gmail API client: OAuth login, ดึงอีเมล unread ใหม่, และติด label priority/category บนอีเมลจริง"""

import os
import time
from functools import lru_cache

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow, InstalledAppFlow
from googleapiclient.discovery import build

import config
from services import store

# อนุญาต OAuth token exchange ผ่าน http://localhost สำหรับ dev เท่านั้น — ห้ามใช้ค่านี้ตอน deploy จริงที่ต้องเป็น https
os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")


def get_login_url(redirect_uri: str) -> str:
    """สร้าง URL ให้ปุ่ม "Login with Google" บน dashboard พาไปหน้า consent ของ Google"""
    flow = Flow.from_client_secrets_file(config.GMAIL_CREDENTIALS_PATH, scopes=config.GMAIL_SCOPES, redirect_uri=redirect_uri)
    auth_url, _state = flow.authorization_url(access_type="offline", include_granted_scopes="true", prompt="consent")
    return auth_url


def handle_oauth_callback(redirect_uri: str, code: str) -> None:
    """แลก authorization code ที่ Google ส่งกลับมาที่ /oauth2callback เป็น token แล้วบันทึกลง token.json"""
    flow = Flow.from_client_secrets_file(config.GMAIL_CREDENTIALS_PATH, scopes=config.GMAIL_SCOPES, redirect_uri=redirect_uri)
    flow.fetch_token(code=code)

    with open(config.GMAIL_TOKEN_PATH, "w") as token_file:
        token_file.write(flow.credentials.to_json())

    _get_service.cache_clear()


def is_logged_in() -> bool:
    """เช็คว่ามี token.json ที่ใช้ได้อยู่ไหม (แค่เช็คเฉยๆ ไม่ trigger flow ใหม่)"""
    if not os.path.exists(config.GMAIL_TOKEN_PATH):
        return False

    creds = Credentials.from_authorized_user_file(config.GMAIL_TOKEN_PATH, config.GMAIL_SCOPES)
    return creds.valid or bool(creds.refresh_token)


def _get_credentials() -> Credentials:
    creds = None
    if os.path.exists(config.GMAIL_TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(config.GMAIL_TOKEN_PATH, config.GMAIL_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(config.GMAIL_CREDENTIALS_PATH, config.GMAIL_SCOPES)
            creds = flow.run_local_server(port=0)

        with open(config.GMAIL_TOKEN_PATH, "w") as token_file:
            token_file.write(creds.to_json())

    return creds


@lru_cache(maxsize=1)
def _get_service():
    return build("gmail", "v1", credentials=_get_credentials())


def _extract_header(headers: list[dict], name: str) -> str:
    return next((h["value"] for h in headers if h["name"].lower() == name.lower()), "")


def fetch_new_emails() -> list[dict]:
    """ดึงเฉพาะอีเมล unread ที่เข้ามาใหม่หลัง sync ครั้งก่อนหน้า (ไม่แตะ backlog เก่า)

    Sync ครั้งแรกสุดจะแค่บันทึกเวลาปัจจุบันเป็นจุดเริ่มแล้วคืน list ว่าง — ไม่ดึงอะไรเลย
    เพื่อไม่ให้ไปประมวลผล unread เก่าที่ค้างอยู่ก่อนเริ่มใช้ระบบ (ดู PLAN.md)
    """
    now = int(time.time())
    since = store.get_last_sync_at()

    if since is None:
        store.set_last_sync_at(now)
        return []

    service = _get_service()
    response = (
        service.users()
        .messages()
        .list(userId="me", q=f"is:unread after:{since}", maxResults=config.MAX_EMAILS_PER_SYNC)
        .execute()
    )
    message_refs = response.get("messages", [])

    emails = []
    for ref in message_refs:
        message_id = ref["id"]
        if store.is_processed(message_id):
            continue

        message = (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="metadata", metadataHeaders=["From", "Subject", "Date"])
            .execute()
        )
        headers = message["payload"].get("headers", [])
        emails.append(
            {
                "id": message_id,
                "thread_id": message["threadId"],
                "sender": _extract_header(headers, "From"),
                "subject": _extract_header(headers, "Subject"),
                "snippet": message.get("snippet", ""),
                "date": _extract_header(headers, "Date"),
            }
        )

    store.set_last_sync_at(now)
    return emails


@lru_cache(maxsize=None)
def _get_or_create_label(label_name: str) -> str:
    """คืน label ID ของ label_name สร้างให้อัตโนมัติถ้ายังไม่มี (รองรับ nested label ผ่าน '/' ในชื่อ)"""
    service = _get_service()
    existing_labels = service.users().labels().list(userId="me").execute().get("labels", [])
    for label in existing_labels:
        if label["name"] == label_name:
            return label["id"]

    created = (
        service.users()
        .labels()
        .create(
            userId="me",
            body={"name": label_name, "labelListVisibility": "labelShow", "messageListVisibility": "show"},
        )
        .execute()
    )
    return created["id"]


def apply_labels(message_id: str, category: str, priority: str) -> None:
    """ติด label หมวดหมู่ + ลำดับความสำคัญบนอีเมลจริงใน Gmail"""
    service = _get_service()
    category_label_id = _get_or_create_label(f"{config.LABEL_PREFIX}/Category/{category}")
    priority_label_id = _get_or_create_label(f"{config.LABEL_PREFIX}/Priority/{priority}")

    service.users().messages().modify(
        userId="me",
        id=message_id,
        body={"addLabelIds": [category_label_id, priority_label_id]},
    ).execute()


def has_reply(thread_id: str) -> bool:
    """เช็คว่า thread นี้มีข้อความที่เราส่งเอง (label SENT) อยู่บ้างไหม แปลว่ามีการตอบกลับไปแล้ว"""
    service = _get_service()
    thread = service.users().threads().get(userId="me", id=thread_id, format="metadata").execute()
    return any("SENT" in message.get("labelIds", []) for message in thread.get("messages", []))
