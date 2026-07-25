"""SQLite persistence: กันประมวลผลอีเมลซ้ำ และเก็บผล classification ให้ dashboard อ่าน (ไม่ใช้ ORM)"""

import sqlite3
from contextlib import closing

import config


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS emails (
            message_id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL,
            sender TEXT NOT NULL,
            subject TEXT NOT NULL,
            snippet TEXT NOT NULL,
            date TEXT NOT NULL,
            category TEXT NOT NULL,
            priority TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )

    # migration: DB จากก่อนมี status column เก็บ replied เป็น 0/1 แทน — เพิ่ม status แล้ว backfill จาก replied
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(emails)").fetchall()}
    if "status" not in existing_columns:
        conn.execute("ALTER TABLE emails ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'")
    if "replied" in existing_columns:
        conn.execute("UPDATE emails SET status = 'replied' WHERE replied = 1 AND status = 'pending'")
    conn.commit()

    return conn


def get_last_sync_at() -> int | None:
    """คืน unix timestamp ของ sync ครั้งล่าสุด หรือ None ถ้ายังไม่เคย sync มาก่อนเลย"""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT value FROM sync_meta WHERE key = 'last_sync_at'").fetchone()
        return int(row["value"]) if row else None


def set_last_sync_at(timestamp: int) -> None:
    """บันทึก unix timestamp ของ sync ปัจจุบัน ใช้เป็นจุดเริ่มของการค้นหาใน sync ครั้งถัดไป"""
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO sync_meta (key, value) VALUES ('last_sync_at', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (str(timestamp),),
        )
        conn.commit()


def is_processed(message_id: str) -> bool:
    """เช็คว่าอีเมลนี้เคยถูก classify ไปแล้วหรือยัง (กันดึงมาซ้ำ)"""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT 1 FROM emails WHERE message_id = ?", (message_id,)).fetchone()
        return row is not None


def save_classification(
    message_id: str,
    thread_id: str,
    sender: str,
    subject: str,
    snippet: str,
    date: str,
    category: str,
    priority: str,
    reason: str,
) -> None:
    """บันทึกผล classification ของ 1 อีเมล (insert หรือ replace ถ้ามีอยู่แล้ว, status เริ่มที่ pending เสมอ)"""
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO emails
                (message_id, thread_id, sender, subject, snippet, date, category, priority, reason, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (message_id, thread_id, sender, subject, snippet, date, category, priority, reason),
        )
        conn.commit()


def get_unreplied() -> list[dict]:
    """คืนอีเมลที่ยังอยู่ในสถานะ pending (ใช้เช็คซ้ำกับ Gmail ทุกรอบ sync ว่ามีการตอบกลับจริงหรือยัง)

    ไม่รวมอีเมลที่ถูก mark 'no_reply_needed' ไว้ — ผู้ใช้ตัดสินใจแล้วว่าไม่ต้องเช็คซ้ำ ประหยัด Gmail API call
    """
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT message_id, thread_id FROM emails WHERE status = 'pending'").fetchall()
        return [dict(row) for row in rows]


def mark_replied(message_id: str) -> None:
    """ทำเครื่องหมายว่าอีเมลนี้มีการตอบกลับแล้ว (เช็คเจอจาก Gmail thread จริงตอน sync — ไม่ใช่ manual)"""
    set_status(message_id, "replied")


def set_status(message_id: str, status: str) -> None:
    """ตั้งสถานะ workflow ของอีเมล 1 ฉบับด้วยตนเองจาก dashboard (pending / replied / no_reply_needed)

    เป็นสถานะฝั่ง dashboard เท่านั้น ไม่แตะ Gmail จริง (ไม่ archive, ไม่ลบ, ไม่ตอบอีเมลจริง)
    """
    with closing(_connect()) as conn:
        conn.execute("UPDATE emails SET status = ? WHERE message_id = ?", (status, message_id))
        conn.commit()


def set_status_bulk(message_ids: list[str], status: str) -> None:
    """ตั้งสถานะเดียวกันให้อีเมลหลายฉบับพร้อมกัน (bulk action บน dashboard)"""
    with closing(_connect()) as conn:
        conn.executemany(
            "UPDATE emails SET status = ? WHERE message_id = ?",
            [(status, message_id) for message_id in message_ids],
        )
        conn.commit()


def get_pending_counts() -> dict[str, int]:
    """นับจำนวนอีเมลที่สถานะยัง pending แยกตาม priority (ใช้แสดง stat tile บน dashboard)"""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT priority, COUNT(*) as count FROM emails WHERE status = 'pending' GROUP BY priority"
        ).fetchall()

    counts = {priority: 0 for priority in config.PRIORITIES}
    for row in rows:
        counts[row["priority"]] = row["count"]
    return counts


def get_all(category: str | None = None) -> list[dict]:
    """คืนอีเมลทั้งหมด (หรือกรองตาม category) เรียงตาม priority: Urgent -> Normal -> Low"""
    with closing(_connect()) as conn:
        if category:
            rows = conn.execute("SELECT * FROM emails WHERE category = ?", (category,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM emails").fetchall()

    priority_rank = {priority: rank for rank, priority in enumerate(config.PRIORITIES)}
    records = [dict(row) for row in rows]
    for record in records:
        record.pop("replied", None)  # legacy column from before the status migration, if present
    records.sort(key=lambda record: priority_rank.get(record["priority"], len(config.PRIORITIES)))
    return records
