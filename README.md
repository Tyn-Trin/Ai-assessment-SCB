# Inbox Triage Agent

ระบบ agent ที่จัดหมวดหมู่และจัดลำดับความสำคัญอีเมล Gmail ให้อัตโนมัติ แก้ปัญหาทีมที่มีอีเมลเข้า 150-200 ฉบับ/วัน อ่าน/จัดลำดับเองไม่ทัน

ทำงานโดยดึงอีเมล unread ใหม่จาก Gmail API แล้วส่ง subject + snippet + sender ให้ Claude อ่านแล้วตัดสินใจ 2 อย่าง: **category** (fixed list: Customer / Internal / Vendor / Meeting / Spam) และ **priority** (Urgent / Normal / Low) พร้อมเหตุผลสั้นๆ จากนั้นนำผลลัพธ์ไปติด label จริงบน Gmail (nested label เช่น `AI/Priority/Urgent`) และบันทึกลง SQLite ให้ dashboard แยกต่างหากอ่านมาแสดงผล

จัดลำดับการทำงานทั้งหมด (fetch → classify → label → reply-check) ด้วย **LangGraph** โดยแยกเป็น 4 node ที่ทำงานต่อกันเป็นลำดับ (sequential, ไม่มี branching จริง) — ใช้ LangGraph แม้ flow จะเป็นเส้นตรง เพราะโค้ดที่แยกเป็น node ชัดเจนอ่านง่ายกว่าฟังก์ชันเรียกต่อกันเฉยๆ 
## Screenshot


## Flow การทำงาน

Sync ทำงานแบบ **on-demand** ผ่านปุ่ม "Sync now" บน dashboard (ไม่มี background worker/cron/Gmail push) — แต่ละครั้งรัน graph ครบ 4 node จบใน 1 request (แผนใน On Production: เปลี่ยนเป็น real-time ผ่าน WebSocket หรือ Gmail push notification (Pub/Sub) แทนการกดปุ่มเอง):

### 1. Fetch — ดึงอีเมลใหม่จาก Gmail

ดึงเฉพาะอีเมล `is:unread` ที่มาถึง **หลัง** จุด sync ครั้งก่อน (watermark เป็น unix timestamp เก็บใน SQLite) ไม่ใช่ `is:unread` ทั้งหมด — กัน backlog เก่าที่ค้างอยู่ก่อนเริ่มใช้ระบบถูกดึงมา classify โดยไม่ตั้งใจ (เสี่ยงกิน Claude token) ไม่มี LLM เกี่ยวข้องในขั้นนี้


### 2. Classify — จัดหมวดหมู่ + ระดับความสำคัญด้วย Claude

ส่ง subject + snippet + sender ของแต่ละอีเมลให้ Claude (`claude-haiku-4-5` ผ่าน `langchain-anthropic` ด้วย structured output) เลือก category จาก fixed list, priority 3 ระดับ, และเหตุผลสั้นๆ กลับมาเป็น pydantic model ตรงๆ


### 3. Label — ติด label จริงบน Gmail + บันทึกผล

ติด nested label บนอีเมลจริงใน Gmail (สร้าง label อัตโนมัติถ้ายังไม่มี เช่น `AI/Category/Customer`, `AI/Priority/Urgent`) และบันทึกผล classification ลง SQLite ให้ dashboard อ่านได้


### 4. Reply check — เช็คว่าตอบกลับไปหรือยัง

เช็คอีเมลที่สถานะยัง pending ว่ามีข้อความที่เราส่งเองอยู่ใน Gmail thread แล้วหรือยัง (auto-detect จาก label `SENT`) ถ้ามีจะอัปเดตสถานะเป็น "ตอบแล้ว" — ผู้ใช้เองก็ mark ทีละฉบับหรือหลายฉบับพร้อมกันว่า "ตอบแล้ว" หรือ "ไม่ต้องตอบ" เองจาก dashboard ได้เช่นกัน (ส่วนนี้ local เท่านั้น ไม่แตะ Gmail จริง)

<!-- แปะรูป sequence diagram flow ที่ 4 (reply check) ตรงนี้ -->


## Tech Stack

| ส่วน | ใช้ |
|---|---|
| Orchestration | LangGraph |
| LLM | Claude (`claude-haiku-4-5` ผ่าน `langchain-anthropic`) |
| Email source | Gmail API (`google-api-python-client`, OAuth `gmail.modify` scope) |
| Persistence | SQLite ผ่าน `sqlite3` stdlib (ไม่มี ORM) |
| Backend | FastAPI |
| Frontend | HTML / CSS / JavaScript (ไม่มี framework, ไม่มี build step) |

## วิธีใช้งาน

### เตรียมก่อนรัน (ทำครั้งเดียว)

1. สร้าง Google Cloud project → เปิดใช้ Gmail API → สร้าง OAuth client ประเภท **Desktop app** → ดาวน์โหลด `credentials.json` มาวางที่ root ของ repo (ทำผ่าน Google Cloud Console เท่านั้น ไม่มีทางทำผ่านโค้ดได้)
2. ติดตั้ง dependency + ตั้งค่า API key:

```bash
pip install -r requirements.txt
cp .env.example .env   # แล้วใส่ ANTHROPIC_API_KEY จริงของคุณ
```

### รันแบบ CLI

```bash
python main.py
```

รัน sync cycle เดียวจบผ่าน LangGraph แล้ว print สรุปผล (เปิดเบราว์เซอร์ให้ consent OAuth เองถ้ายังไม่มี `token.json`)

### รันแบบเว็บ

```bash
uvicorn api:app --reload --port 8000
```

เปิด `http://localhost:8000` กด "Login with Google" ครั้งแรกเพื่อเชื่อมต่อ Gmail แล้วกด "Sync now" เพื่อดึงอีเมลใหม่ ดูตารางจัดลำดับ priority พร้อม preview เนื้อหา, กรองตามหมวดหมู่, mark ว่าตอบแล้ว/ไม่ต้องตอบทีละฉบับหรือหลายฉบับพร้อมกันได้
