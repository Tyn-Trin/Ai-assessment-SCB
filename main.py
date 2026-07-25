"""Entry point: รัน sync cycle เดียวจบผ่าน LangGraph แล้ว print สรุปผล (เปิดเบราว์เซอร์ให้ consent OAuth เองถ้ายังไม่มี token.json)"""

from services.agents import EMPTY_STATE, build_graph


def main() -> None:
    graph = build_graph()
    result = graph.invoke(EMPTY_STATE)
    print(f"ดึงอีเมลใหม่: {result['fetched']} ฉบับ")
    print(f"จัดหมวดหมู่ + ติด label แล้ว: {result['classified']} ฉบับ")
    print(f"อัปเดตสถานะตอบกลับแล้ว: {result['replied_updated']} ฉบับ")


if __name__ == "__main__":
    main()
