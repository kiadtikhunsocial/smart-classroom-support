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


def test_reply_never_claims_ticket_created_and_group_has_no_buttons(monkeypatch):
    _model_returns(monkeypatch, {"reply": "สร้างใบงานให้แล้วค่ะ ช่างจะติดต่อกลับ", "action": "none"})
    assert line_agent.reply("U1", "ช่วยด้วย", {}, {}) is None  # rule bot answers instead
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


@pytest.fixture
def line_io(monkeypatch):
    io = {"rules": [], "agent": [], "replies": [], "loading": [], "saved": {}}
    monkeypatch.setattr(main, "_LINE_EXECUTOR", type("Now", (), {"submit": staticmethod(lambda fn, *a: fn(*a))})())
    monkeypatch.setattr("app.chatbot_core.handle_message",
                        lambda user_id, text, reply_token, group=False: io["rules"].append((user_id, group)) or "ok")
    monkeypatch.setattr("app.chat_session.get_session", lambda uid: {})
    monkeypatch.setattr("app.chat_session.save_session", lambda uid, v: io["saved"].update({uid: v}))
    monkeypatch.setattr("app.line_bot.send_line_reply", lambda tok, text, qr=None, *a, **k: io["replies"].append((text, qr)))
    monkeypatch.setattr("app.line_bot.start_loading", lambda uid, *a: io["loading"].append(uid))
    return io


def test_group_goes_to_agent_only_with_own_session(line_io, monkeypatch):
    monkeypatch.setattr(line_agent, "reply",
                        lambda uid, text, s, p, group=False: line_io["agent"].append((uid, group)) or ("ตอบในกลุ่ม", []))
    main._process_line_text("U1", "แจ้งซ่อม", "rt", "G1", True)
    main._process_line_text("U1", "จอเสีย", "rt", "", False)
    assert line_io["agent"] == [("grp-G1-U1", True)]          # never the repair form in a group
    assert line_io["rules"] == [("U1", False)] and line_io["loading"] == ["U1"]
    assert line_io["replies"][0] == ("ตอบในกลุ่ม", None)        # no quick-reply buttons in groups
    assert "grp-G1-U1" in line_io["saved"]


def test_group_agent_failure_sends_private_chat_hint(line_io, monkeypatch):
    monkeypatch.setattr(line_agent, "reply", lambda *a, **k: None)
    main._process_line_text("U1", "ขอเบอร์ช่างหน่อย", "rt", "G1", True)
    assert line_io["replies"] == [(main._GROUP_FALLBACK, None)]


def test_group_messages_ignored_when_agent_off(monkeypatch):
    seen = []
    monkeypatch.setattr(main, "_line_request_trusted", lambda *a: True)
    monkeypatch.setattr(main, "_claim_line_event", lambda *_: True)
    monkeypatch.setattr(main, "_process_line_text", lambda *a: seen.append(a))
    ev = {"type": "message", "replyToken": "rt", "source": {"type": "group", "groupId": "G1", "userId": "U1"},
          "message": {"type": "text", "text": "บอท สวัสดี"}}
    from fastapi.testclient import TestClient
    client = TestClient(main.app)
    monkeypatch.setattr(line_agent, "ENABLED", False)
    client.post("/api/line/webhook", json={"events": [ev]})
    assert seen == []
    monkeypatch.setattr(line_agent, "ENABLED", True)
    client.post("/api/line/webhook", json={"events": [ev]})
    assert seen == [("U1", "สวัสดี", "rt", "G1", True)]


def test_user_tickets_query_runs_on_real_db():
    from sqlalchemy import text as sql
    from app.models import SessionLocal
    try:
        with SessionLocal() as db:
            db.execute(sql("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Local database unavailable: {exc}")
    assert line_agent._user_tickets("U-nobody-has-this-id") == ""
    assert line_agent._user_tickets("grp-G-U1") == ""  # group ids never read tickets


def test_ticket_lookup_error_is_not_reported_as_no_tickets(monkeypatch):
    seen = {}
    _model_returns(monkeypatch, {"reply": "ตรวจสอบได้ที่ปุ่มด้านล่างค่ะ", "action": "track"})

    def boom(uid):
        raise RuntimeError("db down")
    monkeypatch.setattr(line_agent, "_user_tickets", boom)
    real = ai_client._post
    monkeypatch.setattr(ai_client, "_post", lambda body, *a: seen.setdefault("body", body) and real(body, *a))
    assert line_agent.reply("U1", "งานซ่อมเสร็จยัง", {}, {})[1] == ["งานของฉัน"]
    assert "ไม่มีใบงาน" not in json.dumps(seen["body"], ensure_ascii=False)


def test_stray_cjk_is_cleaned(monkeypatch):
    _model_returns(monkeypatch, {"reply": "ถอดปลั๊กทิ้งไว้ 30 秒 แล้วเสียบใหม่ค่ะ", "action": "none"})
    assert line_agent.reply("U1", "จอค้าง", {}, {})[0] == "ถอดปลั๊กทิ้งไว้ 30 วินาที แล้วเสียบใหม่ค่ะ"


def test_cancel_mid_repair_form_does_not_become_reporter_name(monkeypatch):
    state = {"phase": "collecting", "fields": {}, "_ask_field": "name"}
    monkeypatch.setattr(chatbot_core, "get_session", lambda _uid: dict(state))
    monkeypatch.setattr(chatbot_core, "save_session", lambda _uid, value: (state.clear(), state.update(value)))
    monkeypatch.setattr("app.gemini_service.extract_fields_ai",
                        lambda *a: (_ for _ in ()).throw(AssertionError("must not extract fields")))
    out = chatbot_core._dispatch("U1", "ยกเลิกครับ", "")
    assert "ยกเลิกการแจ้งซ่อมแล้ว" in out and state["phase"] == "new" and state["fields"] == {}
