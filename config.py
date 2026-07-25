import os

from dotenv import load_dotenv

load_dotenv()

# --- LLM (classifier) ---
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
CLAUDE_MODEL = "claude-haiku-4-5"

if not ANTHROPIC_API_KEY:
    raise RuntimeError("ANTHROPIC_API_KEY is not set — check your .env file")

# --- Gmail (fetch + label) ---
GMAIL_CREDENTIALS_PATH = "credentials.json"
GMAIL_TOKEN_PATH = "token.json"
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
LABEL_PREFIX = "AI"  # ใช้สร้าง nested label เช่น AI/Priority/Urgent, AI/Category/Customer

# --- Classification scheme ---
CATEGORIES = ["Customer", "Internal", "Vendor", "Meeting", "Spam"]
PRIORITIES = ["Urgent", "Normal", "Low"]

# --- Reply-status workflow ---
STATUSES = ["pending", "replied", "no_reply_needed"]

# --- Persistence ---
DB_PATH = "triage.db"

# --- Sync safety ---
MAX_EMAILS_PER_SYNC = 50  # เพดานจำนวนอีเมลต่อ 1 sync กันไว้ไม่ให้ token/label ยิงเกินควบคุมถ้า query เพี้ยน
