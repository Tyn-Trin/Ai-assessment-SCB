"""นิยาม 4 agent nodes (fetch, classify, label, reply_check) และประกอบเป็น LangGraph StateGraph"""

from langgraph.graph import END, START, StateGraph

from models.schemas import GraphState
from services import gmail_client, store
from services.classifier import classify_email


def fetch_node(state: GraphState) -> GraphState:
    """เรียก fetch_new_emails ตรงๆ คืนอีเมล unread ใหม่เข้า state (ไม่มี LLM เกี่ยวข้อง)"""
    emails = gmail_client.fetch_new_emails()
    return {**state, "emails": emails, "fetched": len(emails)}


def classify_node(state: GraphState) -> GraphState:
    """ส่งอีเมลแต่ละฉบับใน state ให้ Claude classify ทีละฉบับ"""
    classifications = []
    for email in state["emails"]:
        result = classify_email(email)
        classifications.append({**email, **result.model_dump()})
    return {**state, "classifications": classifications, "classified": len(classifications)}


def label_node(state: GraphState) -> GraphState:
    """เอาผลจาก classify_node ไปติด label จริงใน Gmail + บันทึกลง SQLite"""
    for item in state["classifications"]:
        gmail_client.apply_labels(item["id"], item["category"], item["priority"])
        store.save_classification(
            message_id=item["id"],
            thread_id=item["thread_id"],
            sender=item["sender"],
            subject=item["subject"],
            snippet=item["snippet"],
            date=item["date"],
            category=item["category"],
            priority=item["priority"],
            reason=item["reason"],
        )
    return {**state, "labeled": len(state["classifications"])}


def reply_check_node(state: GraphState) -> GraphState:
    """เช็คซ้ำเฉพาะอีเมลเก่าที่ยังไม่ตอบกลับ ว่าตอนนี้มีการตอบกลับใน Gmail แล้วหรือยัง"""
    updated = 0
    for record in store.get_unreplied():
        if gmail_client.has_reply(record["thread_id"]):
            store.mark_replied(record["message_id"])
            updated += 1
    return {**state, "replied_updated": updated}


def build_graph():
    """ประกอบ StateGraph: fetch -> classify -> label -> reply_check แล้ว compile"""
    graph = StateGraph(GraphState)
    graph.add_node("fetch", fetch_node)
    graph.add_node("classify", classify_node)
    graph.add_node("label", label_node)
    graph.add_node("reply_check", reply_check_node)

    graph.add_edge(START, "fetch")
    graph.add_edge("fetch", "classify")
    graph.add_edge("classify", "label")
    graph.add_edge("label", "reply_check")
    graph.add_edge("reply_check", END)

    return graph.compile()


EMPTY_STATE: GraphState = {
    "emails": [],
    "classifications": [],
    "fetched": 0,
    "classified": 0,
    "labeled": 0,
    "replied_updated": 0,
}
