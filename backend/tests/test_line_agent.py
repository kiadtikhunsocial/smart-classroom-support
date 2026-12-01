"""LINE agent: free-form chat goes to the AI employee; commands, forms and products stay on rules."""
import json

import pytest

import app.main as main
from app import ai_client, chatbot_core, chatbot_helpers, chatbot_knowledge, line_agent


@pytest.fixture
def chat(monkeypatch):
    state = {"phase": "new"}
    monkeypatch.setattr(chatbot_core, "get_session", lambda _uid: dict(state))
    monkeypatch.setattr(chatbot_core, "save_session", lambda _uid, value: state.update(value))
    monkeypatch.setattr(chatbot_helpers, "get_profile", lambda _uid: {"name": "ครูเอ"})
    monkeypatch.setattr(chatbot_helpers, "save_profile", lambda *a, **k: None)
    monkeypatch.setattr(chatbot_helpers, "log_conversation", lambda *a, **k: None)
    monkeypatch.setattr(chatbot_helpers, "record_faq_interaction", lambda *a, **k: None)
    monkeypatch.setattr(chatbot_helpers, "get_cached_faq_reply", lambda *a, **k: None)
    monkeypatch.setattr(chatbot_knowledge, "answer_for_question", lambda *_: None)
    calls = []
    monkeypatch.setattr(line_agent, "is_enabled", lambda: True)
    monkeypatch.setattr(line_agent, "reply",
                        lambda uid, text, *a, **k: calls.append(text) or ("คำตอบจากพนักงาน AI", ["แจ้งซ่อม"]))
    return {"state": state, "calls": calls}


def test_free_text_goes_to_agent_with_buttons(chat):
    out = chatbot_core.handle_message("U1", "เครื่องมันงอแงอีกแล้วอะ เปิดมาเสียงหายไปเฉยเลย", "")
    assert out == "คำตอบจากพนักงาน AI" and len(chat["calls"]) == 1
    assert chat["state"]["_pending_qr"] == ["แจ้งซ่อม"]


@pytest.mark.parametrize("text", ["สินค้า", "ขอแจ้งซ่อม", "ติดต่อเรา", "แจ้งซ่อม", "งานของฉัน", "เมนู",
                                  "Iwa AiBoard 86"])
def test_rich_menu_and_commands_never_reach_agent(chat, monkeypatch, text):
    monkeypatch.setattr(chatbot_core, "_dispatch", lambda *a, **k: "rule flow")
    monkeypatch.setattr(chatbot_core, "_answer_track", lambda *a, **k: "rule track")
    chatbot_core.handle_message("U1", text, "")
    assert chat["calls"] == []


def test_agent_skipped_mid_form_and_for_web(chat, monkeypatch):
    monkeypatch.setattr(chatbot_core, "_dispatch", lambda *a, **k: "rule flow")
    chat["state"]["phase"] = "collecting"
    chatbot_core.handle_message("U1", "สวัสดีค่ะ วันนี้อากาศดีนะ", "")
    chat["state"]["phase"] = "new"
    assert not chatbot_core._line_agent_eligible("web-x", "สวัสดี", "greeting", "new", {}, False)
    assert chat["calls"] == []


def test_agent_failure_falls_back_to_rules(chat, monkeypatch):
    monkeypatch.setattr(line_agent, "reply", lambda *a, **k: None)
    out = chatbot_core.handle_message("U1", "สวัสดีค่ะ", "")
    assert out and "คำตอบจากพนักงาน AI" not in out


def _model_returns(monkeypatch, payload):
    monkeypatch.setattr(line_agent, "ENABLED", True)
    monkeypatch.setattr(ai_client, "is_available", lambda: True)
    monkeypatch.setattr(line_agent, "_context_block", lambda: "KB")
    monkeypatch.setattr(line_agent, "_user_tickets", lambda uid: "")
    line_agent._breaker.update(failures=0, open_until=0.0)
    text = payload if isinstance(payload, str) or payload is None else json.dumps(payload, ensure_ascii=False)
    monkeypatch.setattr(ai_client, "_post", lambda body, timeout, retries=1:
                        None if text is None else {"candidates": [{"content": {"parts": [{"text": text}]}}]})


def test_reply_drops_thinking_and_maps_action(monkeypatch):
    _model_returns(monkeypatch, {"think": "ลูกค้าหงุดหงิด", "reply": "ขออภัยในความไม่สะดวกค่ะ", "action": "start_repair"})
    out, buttons = line_agent.reply("U1", "ไม่หายเลย", {}, {})
    assert out == "ขออภัยในความไม่สะดวกค่ะ" and "ลูกค้าหงุดหงิด" not in out
    assert buttons == ["แจ้งซ่อม", "ติดต่อเจ้าหน้าที่"]


def test_reply_never_claims_ticket_created_and_group_has_no_repair_buttons(monkeypatch):
    _model_returns(monkeypatch, {"reply": "สร้างใบงานให้แล้วค่ะ ช่างจะติดต่อกลับ", "action": "none"})
    out, buttons = line_agent.reply("U1", "ช่วยด้วย", {}, {})
    assert "สร้างใบงานให้แล้ว" not in out and buttons == ["แจ้งซ่อม", "ติดต่อเจ้าหน้าที่"]
    _model_returns(monkeypatch, {"reply": "ทักแชตส่วนตัวมาได้เลยค่ะ", "action": "start_repair"})
    assert line_agent.reply("grp-G-U1", "จอเสีย", {}, {}, group=True) == ("ทักแชตส่วนตัวมาได้เลยค่ะ", [])


def test_repeated_failures_pause_agent(monkeypatch):
    _model_returns(monkeypatch, None)
    for _ in range(line_agent.BREAKER_FAILURES):
        assert line_agent.reply("U1", "สวัสดี", {}, {}) is None
    assert line_agent._breaker["open_until"] > 0
    assert line_agent.is_enabled() is False
    line_agent._breaker.update(failures=0, open_until=0.0)


def test_pii_masked_before_model(monkeypatch):
    seen = {}
    _model_returns(monkeypatch, {"reply": "รับทราบค่ะ", "action": "none"})
    real = ai_client._post
    monkeypatch.setattr(ai_client, "_post", lambda body, *a: seen.setdefault("body", body) and real(body, *a))
    line_agent.reply("U1", "เบอร์ผม 0812345678 ครับ", {"history": [{"u": "โทร 0899999999", "b": "ค่ะ"}]}, {})
    dumped = json.dumps(seen["body"], ensure_ascii=False)
    assert "0812345678" not in dumped and "0899999999" not in dumped


def test_group_messages_need_mention_or_wake_word():
    assert main._line_group_request({"text": "ประชุมกี่โมง"}) == ""
    assert main._line_group_request({"text": "บอท จอห้อง 3 ไม่ติด"}) == "จอห้อง 3 ไม่ติด"
    assert main._line_group_request({"text": "น้องบอท, ช่วยหน่อย"}) == "ช่วยหน่อย"
    msg = {"text": "@iwarichud ราคาจอ 86 นิ้ว",
           "mention": {"mentionees": [{"index": 0, "length": 11, "isSelf": True}]}}
    assert main._line_group_request(msg) == "ราคาจอ 86 นิ้ว"
    other = {"text": "@สมชาย ไปกินข้าว", "mention": {"mentionees": [{"index": 0, "length": 6}]}}
    assert main._line_group_request(other) == ""


def test_group_chat_uses_separate_session_and_no_loading(monkeypatch):
    seen = []
    monkeypatch.setattr(main, "_LINE_EXECUTOR", type("Now", (), {"submit": staticmethod(lambda fn, *a: fn(*a))})())
    monkeypatch.setattr("app.chatbot_core.handle_message",
                        lambda user_id, text, reply_token, group=False: seen.append((user_id, group)) or "ok")
    monkeypatch.setattr("app.chat_session.get_session", lambda uid: {})
    monkeypatch.setattr("app.line_bot.send_line_reply", lambda *a, **k: True)
    loading = []
    monkeypatch.setattr("app.line_bot.start_loading", lambda uid, *a: loading.append(uid))
    main._process_line_text("U1", "จอเสีย", "rt", "G1", True)
    main._process_line_text("U1", "จอเสีย", "rt", "", False)
    assert seen == [("grp-G1-U1", True), ("U1", False)] and loading == ["U1"]
