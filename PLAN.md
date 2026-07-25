# PLAN.md

## Problem

SCB ทีมหนึ่งมีอีเมลเข้า Gmail 150-200 ฉบับ/วัน คนอ่าน/จัดลำดับความสำคัญเองไม่ทัน ต้องการ AI agent ที่ดึงอีเมลจริงจาก Gmail, จัดหมวดหมู่ + จัดลำดับความสำคัญให้อัตโนมัติ, แล้วแสดงผลทั้งในรูปแบบ label บน Gmail จริง และหน้า dashboard แยกต่างหาก

โจทย์นี้เป็นโจทย์ปากเปล่า ไม่มีเอกสารสเปกจาก SCB — รายละเอียด (priority levels, category list, tech stack) เป็นการตัดสินใจร่วมกันระหว่างผู้เขียนกับ Claude ระบุไว้ในหัวข้อ "Key decisions" ด้านล่าง

## Architecture

LangGraph `StateGraph` แบบ 3 node ทำงานต่อกันเป็นลำดับ (sequential, ไม่มี branching จริง — ดูเหตุผลใน "Key decisions") ประกอบใน `services/agents.py`:

```
START --> fetch_node --> classify_node --> label_node --> END
            [Gmail API]   [Claude ผ่าน LangChain]   [Gmail API + SQLite]
```

1. **`fetch_node`** (เรียก `services/gmail_client.py: fetch_new_emails`) — ดึงอีเมล `is:unread` จาก Gmail API, กรองอีเมลที่เคย process แล้วออกด้วยการเช็ค message ID กับ SQLite (`services/store.py: is_processed`) คืน raw email dict (`id`, `sender`, `subject`, `snippet`, `date`) เข้า state — ไม่มี LLM เกี่ยวข้องในขั้นนี้
2. **`classify_node`** (เรียก `services/classifier.py: classify_email` ต่ออีเมล) — ส่ง subject + snippet + sender ให้ Claude (`claude-haiku-4-5` ผ่าน `ChatAnthropic.with_structured_output(EmailClassification)`) เลือก category (fixed list) + priority (3 ระดับ) + เหตุผลสั้นๆ คืนกลับมาเป็น pydantic model ตรงๆ ไม่ต้อง parse text เอง
3. **`label_node`** — วนลูปผลลัพธ์จาก `classify_node` ทีละฉบับ: (a) เรียก Gmail API ติด label จริงบนอีเมล (สร้าง label อัตโนมัติถ้ายังไม่มี) (b) บันทึกผลลง SQLite ให้ dashboard อ่านได้

State ที่ไหลผ่านทั้ง 3 node คือ `GraphState` (ใน `models/schemas.py`): `emails`, `classifications`, `fetched`, `classified`, `labeled`

Sync ทำงานแบบ **on-demand** ผ่าน `POST /sync` (รัน graph จบใน 1 request) — ไม่มี background worker, cron, หรือ Gmail push notification (Pub/Sub) เพราะเกินความจำเป็นของ prototype ระดับ assessment — dashboard มีปุ่ม "Sync now" เรียก endpoint นี้ตรงๆ

## Key decisions

- **Login ผ่านหน้าเว็บ (ปุ่ม "Login with Google") แทนการรัน `python main.py` ใน terminal ให้เปิด browser เอง** — เพิ่ม `GET /login` (redirect ไปหน้า consent ของ Google), `GET /oauth2callback` (แลก code เป็น token, บันทึก `token.json`), `GET /auth/status` (เช็คว่า login อยู่ไหม ให้ dashboard เปิด/ปิดปุ่ม Sync) ใน `routers/emails.py` — ใช้ `credentials.json` (Desktop app client) ตัวเดิม ไม่ต้องสร้าง OAuth client ใหม่ เพราะ Google อนุญาต Desktop app client ให้ redirect กลับ `http://localhost` พอร์ตไหนก็ได้อยู่แล้ว **ยังเป็น single-tenant** (เข้าถึงได้แค่ inbox ของ Gmail account ที่อยู่ใน Test users list เดียวที่ล็อกอินไว้ ไม่ใช่ multi-user app) — ตรงตามที่ตกลงกันไว้ ไม่ทำ full multi-tenant (เก็บ token แยกราย user) เพราะเกินสโคปของ prototype นี้
- **Fetch เฉพาะอีเมลหลัง "จุดเริ่ม sync" ครั้งก่อน ไม่ใช่ `is:unread` ทั้งหมด** — ระหว่างเทสจริงพบว่าถ้า query `is:unread` เฉยๆ โดยไม่กรองเวลา ระบบจะพยายามดึง+classify unread เก่าที่ค้างอยู่ใน inbox มาก่อนหน้าทั้งหมด ไม่ใช่แค่เมลใหม่ ซึ่งเสี่ยงกิน Claude token/cost แบบไม่ตั้งใจถ้า inbox มี backlog เยอะ แก้โดยเก็บ `last_sync_at` (unix timestamp) ไว้ใน SQLite (`sync_meta` table): **sync ครั้งแรกสุดจะไม่ดึงอะไรเลย** แค่บันทึกเวลาปัจจุบันเป็นจุดเริ่ม (ตัด backlog เก่าทิ้งไปเลยโดยเจตนา) ทุก sync ถัดไปจะ query แค่ `is:unread after:{last_sync_at}` แล้วขยับ watermark ไปเป็นเวลาปัจจุบันทุกครั้งที่ sync จบ — ผลคือระบบจะ "เห็น" แค่เมลที่มาถึงหลังจากเริ่มรันระบบเท่านั้น ตรงกับพฤติกรรมที่ต้องการ (เปิดระบบไว้เฉยๆ ไม่มีอะไรเกิดขึ้น, มีเมลมาใหม่ค่อย sync ไปดึงมา)
- **`MAX_EMAILS_PER_SYNC` เป็นเพดานอีกชั้น** (ใน `config.py`, ปัจจุบัน 50) — กันไว้เผื่อ query เพี้ยนหรือ watermark ผิดพลาด จะได้ไม่มีทาง sync ครั้งเดียวไปเรียก Claude เกินจำนวนนี้โดยไม่ตั้งใจ
- **ใช้ LangGraph** แม้ pipeline นี้จะเป็นเส้นตรงจริงๆ ไม่มี branch/loop/conditional เลย (พิจารณาแล้วว่าจะตัดออกก่อน แต่ตัดสินใจกลับมาใช้ เพราะโค้ดที่แยกเป็น node ชัดเจน + `StateGraph` ประกอบ edge ให้เห็น flow ตรงๆ อ่านง่ายกว่าฟังก์ชันเรียกต่อกันเฉยๆ — เหมือนกับเหตุผลของโปรเจกต์อ้างอิง Bangkok Bank ที่ใช้ LangGraph ทั้งที่ flow ก็เป็นเส้นตรงเช่นกัน)
- **ไม่ใช้ ChromaDB/sentence-transformers** — งานนี้เป็น classification/action ต่ออีเมลแต่ละฉบับ ไม่ใช่ RAG ไม่มี knowledge base ให้ค้น จึงไม่มี retrieval step
- **Priority ตัดสินโดย LLM อ่านเนื้อหา ไม่ใช่ rule-based ล้วนๆ** — 3 ระดับ Urgent/Normal/Low ให้ Claude อ่าน subject+snippet+sender แล้วตัดสินตามบริบท เพื่อจับความเร่งด่วนที่ signal ตายตัว (เช่น sender list, keyword) จับไม่ได้ครบ
- **Category เป็น fixed list ที่กำหนดเอง** — Customer / Internal / Vendor / Meeting / Spam — ไม่ให้ LLM สร้าง category เองแบบ dynamic เพื่อให้ label บน Gmail จำนวนจำกัด คาดเดาได้ และ evaluate ได้ง่าย
- **Sync แบบ on-demand ผ่าน HTTP endpoint** ไม่ใช่ background worker/cron — เพราะเป้าหมายคือ prototype ที่ demo ได้ ไม่ใช่ production service ที่ต้องรันตลอดเวลา
- **SQLite ผ่าน `sqlite3` stdlib ตรงๆ ไม่มี ORM** — เหตุผลเดียวกับโปรเจกต์อ้างอิง: ไม่มี business entity ที่ซับซ้อนพอจะคุ้มกับ ORM ต้องการแค่ dedup + persist ผลลัพธ์ให้ dashboard อ่าน
- **Gmail label แบบ nested** (`AI/Priority/Urgent`, `AI/Category/Customer`) — ใช้ฟีเจอร์ nested label ของ Gmail (label name มี `/`) ให้ label กลุ่มเดียวกันแสดงรวมกันใน sidebar แทนที่จะเป็น label แบนราบปนกัน
- **OAuth scope `gmail.modify`** (ไม่ใช่ `gmail.readonly` หรือ full `mail.google.com`) — ต้องการสิทธิ์แค่อ่าน + ติด label ไม่ต้องการสิทธิ์ลบ/ส่งอีเมล

## Folder layout

Mirror โครงสร้างของโปรเจกต์อ้างอิง (`../Ai-assessment-BangkokBank`): `config.py` เก็บ constants ทั้งหมด, `models/schemas.py` เก็บ pydantic/API models, `services/` เก็บ business logic, `routers/` เก็บ FastAPI endpoint, `main.py` เป็น CLI entry, `api.py` เป็น FastAPI entry, `frontend/` เป็น HTML/CSS/JS ธรรมดาไม่มี build step

ไฟล์ที่ต่างจากโปรเจกต์อ้างอิงเพราะโดเมนต่างกัน:
- `services/gmail_client.py` — แทนที่ `services/retriever_tool.py` + `services/vector_store.py` (ไม่มี vector store ในงานนี้)
- `services/classifier.py` — ฟังก์ชัน `classify_email` เดี่ยวๆ ที่ `services/agents.py` เรียกใช้ใน `classify_node` (แยกออกมาจาก node เพราะเป็น pure LLM call ที่ทดสอบเดี่ยวได้)
- `services/agents.py` — 3 node (`fetch_node`, `classify_node`, `label_node`) + `build_graph()` เทียบเท่ากับของโปรเจกต์อ้างอิงแต่มี 3 node แทนที่จะเป็น 2 เพราะแยกขั้น "ติด label ใน Gmail จริง" ออกจากขั้น classify
- `services/store.py` — ใหม่ทั้งหมด เพราะโปรเจกต์นี้ต้องมี state ข้ามการรัน (dedup + persist สำหรับ dashboard) ซึ่งโปรเจกต์อ้างอิงไม่ต้องการ (ตอบคำถามครั้งเดียวจบ ไม่ต้องจำอะไรข้ามรอบ)

## Prerequisite ภายนอกโค้ด

ต้องสร้าง Google Cloud project → เปิดใช้ Gmail API → สร้าง OAuth client ประเภท **Desktop app** → ดาวน์โหลด `credentials.json` มาวางที่ root ของ repo ก่อนรันครั้งแรก (ทำผ่าน Google Cloud Console เท่านั้น ไม่มีทางทำผ่านโค้ดได้)

## Verification

1. `python main.py` ครั้งแรก → เบราว์เซอร์เปิด OAuth consent → เช็คว่า `token.json` ถูกสร้าง
2. เช็คว่าอีเมล unread จริงถูกดึงมา classify ได้สมเหตุสมผล และ label ใหม่ไปโผล่ใน Gmail จริง
3. `uvicorn api:app --reload --port 8000` → เปิดหน้าเว็บ → กด "Sync now" → เช็คตารางเรียงตาม priority และ filter ตาม category ได้
4. Sync ซ้ำรอบสอง → เช็คว่าอีเมลที่ process แล้วไม่ถูกดึงมา classify ซ้ำ (dedup ผ่าน SQLite ทำงานถูกต้อง)
