"""เรียก Claude ผ่าน LangChain (ไม่มี LangGraph — ดู PLAN.md) เพื่อจัดหมวดหมู่ + ลำดับความสำคัญของอีเมล 1 ฉบับ"""

from langchain_anthropic import ChatAnthropic

import config
from models.schemas import EmailClassification

_llm = ChatAnthropic(model=config.CLAUDE_MODEL, api_key=config.ANTHROPIC_API_KEY)
_structured_llm = _llm.with_structured_output(EmailClassification)

_SYSTEM_PROMPT = f"""\
คุณคือผู้ช่วยจัดลำดับความสำคัญอีเมลให้ทีมงานธนาคาร SCB
หน้าที่ของคุณคืออ่านอีเมล 1 ฉบับ แล้วจัดหมวดหมู่และลำดับความสำคัญ

Category ต้องเลือกจากตัวเลือกนี้เท่านั้น: {", ".join(config.CATEGORIES)}
Priority ต้องเลือกจากตัวเลือกนี้เท่านั้น: {", ".join(config.PRIORITIES)}
  - Urgent: ต้องการการตอบกลับ/action ภายในวันนี้ เช่น ลูกค้าร้องเรียน, ปัญหาระบบล่ม, deadline ใกล้
  - Normal: งานประจำที่ตอบภายในไม่กี่วันได้ เช่น สอบถามทั่วไป, นัดประชุมล่วงหน้า
  - Low: ไม่ต้อง action หรือ action ได้ทีหลัง เช่น newsletter, ข้อมูลทั่วไป, สแปม

ให้เหตุผลสั้นๆ 1 ประโยคประกอบการตัดสินใจ
"""


def classify_email(email: dict) -> EmailClassification:
    """รับอีเมล 1 ฉบับ (sender, subject, snippet) คืน EmailClassification จาก Claude"""
    user_message = f"จาก: {email['sender']}\nหัวข้อ: {email['subject']}\nเนื้อหาโดยย่อ: {email['snippet']}"

    return _structured_llm.invoke(
        [
            ("system", _SYSTEM_PROMPT),
            ("human", user_message),
        ]
    )
