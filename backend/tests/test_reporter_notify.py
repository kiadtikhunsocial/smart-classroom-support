"""Blueprint §25 (tell the LINE reporter about status changes) and §26.3 Workflow C
(after a repair the reporter presses [ใช้งานได้แล้ว] or [ยังมีปัญหา])."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

import app.main as main
from app import reporter_notify
from app.models import (AuditLog, Device, Organization, RepairTicket, SessionLocal, TicketUpdate,
                        init_db)


@pytest.fixture
def line_ticket(monkeypatch):
    """A resolved ticket that came from a verified LINE conversation."""
    try:
        init_db()
        db = SessionLocal()
        db.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Local database unavailable: {exc}")
    suffix = uuid.uuid4().hex[:8].upper()
    org = Organization(code=f"RN{suffix[:6]}", name="reporter notify test")
    db.add(org); db.flush()
    device = Device(device_id=f"RN{suffix[:6]}-PJ-01", organization_id=org.id,
                    device_type="Projector", status="active")
    db.add(device); db.flush()
    ticket = RepairTicket(ticket_id=f"TK.RN{suffix}", organization_id=org.id, device_id=device.device_id,
                          title="จอไม่ติด", priority="normal", status="resolved",
                          line_user_id=f"U-reporter-{suffix}", assigned_to="ช่างเอ")
    db.add(ticket); db.flush()
    db.add(TicketUpdate(ticket=ticket, from_status="in_progress", to_status="resolved",
                        note="เปลี่ยนสายไฟ", author_name="ช่างเอ", author_role="it_support"))
    db.commit()

    pushes, events = [], []
    monkeypatch.setattr(reporter_notify, "send_line_push_message",
                        lambda to, message: pushes.append((to, message)) or True)
    monkeypatch.setattr("app.ticket_rating_invite.send_line_push",
                        lambda to, message: pushes.append((to, {"type": "text", "text": message})) or True)
    monkeypatch.setattr(main, "_notify_n8n", lambda event, payload: events.append((event, payload)))
    try:
        yield {"db": db, "ticket_id": ticket.ticket_id, "uid": ticket.line_user_id,
               "pushes": pushes, "events": events}
    finally:
        db.rollback()
        t = db.execute(select(RepairTicket).where(RepairTicket.ticket_id == ticket.ticket_id)).scalar_one()
        db.query(TicketUpdate).filter(TicketUpdate.ticket_id == t.id).delete(synchronize_session=False)
        db.query(AuditLog).filter(AuditLog.entity_id == t.ticket_id).delete(synchronize_session=False)
        db.delete(t); db.flush()
        db.query(Device).filter(Device.device_id == device.device_id).delete(synchronize_session=False)
        db.flush()
        db.delete(db.get(Organization, org.id)); db.commit()
        db.close()


def _reload(db, ticket_id):
    db.expire_all()
    return db.execute(select(RepairTicket).where(RepairTicket.ticket_id == ticket_id)).scalar_one()


def test_postback_data_is_parsed_strictly():
    assert reporter_notify.parse_confirm_postback("action=confirm_fix&ticket=TK-1&answer=yes") == ("TK-1", "yes")
    assert reporter_notify.parse_confirm_postback("action=confirm_fix&ticket=TK-1&answer=maybe") is None
    assert reporter_notify.parse_confirm_postback("action=menu&ticket=TK-1&answer=yes") is None
    assert reporter_notify.parse_confirm_postback("ติดต่อแอดมิน") is None


def test_confirm_message_has_both_buttons():
    msg = reporter_notify.confirm_message("TK-9")
    assert msg["type"] == "template" and msg["altText"] and msg["template"]["type"] == "confirm"
    assert len(msg["template"]["text"]) <= 240
    actions = msg["template"]["actions"]
    assert [a["label"] for a in actions] == ["ใช้งานได้แล้ว", "ยังมีปัญหา"]
    assert all(a["type"] == "postback" and "ticket=TK-9" in a["data"] for a in actions)


def test_resolved_sends_confirm_buttons_to_line_reporter(line_ticket):
    assert reporter_notify.notify_status(line_ticket["ticket_id"], "resolved") is True
    to, msg = line_ticket["pushes"][0]
    assert to == line_ticket["uid"] and msg["type"] == "template"
    assert line_ticket["ticket_id"] in msg["template"]["text"]


def test_no_push_when_status_moved_on_or_no_line_reporter(line_ticket):
    db = line_ticket["db"]
    assert reporter_notify.notify_status(line_ticket["ticket_id"], "in_progress") is False  # it is resolved
    t = _reload(db, line_ticket["ticket_id"])
    t.line_user_id = None
    db.commit()
    assert reporter_notify.notify_status(line_ticket["ticket_id"], "resolved") is False
    assert line_ticket["pushes"] == []


def test_waiting_user_message_carries_staff_note(line_ticket):
    db = line_ticket["db"]
    t = _reload(db, line_ticket["ticket_id"])
    t.status = "waiting_user"
    db.add(TicketUpdate(ticket=t, from_status="resolved", to_status="waiting_user",
                        note="ช่วยส่งรูปหน้าจอ", author_name="ช่างเอ", author_role="it_support"))
    db.commit()
    assert reporter_notify.notify_status(line_ticket["ticket_id"], "waiting_user") is True
    assert "ช่วยส่งรูปหน้าจอ" in line_ticket["pushes"][0][1]["text"]


def test_yes_closes_ticket_and_invites_rating(line_ticket):
    reply = reporter_notify.handle_confirm(line_ticket["uid"], line_ticket["ticket_id"], "yes")
    assert "ปิดใบงาน" in reply
    t = _reload(line_ticket["db"], line_ticket["ticket_id"])
    assert t.status == "closed" and t.closed_at is not None and t.rating_invited_at is not None
    last = line_ticket["db"].execute(select(TicketUpdate).where(TicketUpdate.ticket_id == t.id)
                                     .order_by(TicketUpdate.id.desc())).scalars().first()
    assert last.author_role == "reporter" and last.to_status == "closed"
    assert line_ticket["events"][0][0] == "ticket.status_changed"
    assert [to for to, _ in line_ticket["pushes"]] == [line_ticket["uid"]]  # the rating invite
    # the reporter is not told about their own action
    assert reporter_notify.notify_status(line_ticket["ticket_id"], "closed") is False


def test_no_sends_ticket_back_to_staff(line_ticket):
    reply = reporter_notify.handle_confirm(line_ticket["uid"], line_ticket["ticket_id"], "no")
    assert "ส่งใบงาน" in reply
    t = _reload(line_ticket["db"], line_ticket["ticket_id"])
    assert t.status == "in_progress" and t.resolved_at is None
    assert reporter_notify.notify_status(line_ticket["ticket_id"], "in_progress") is False


def test_other_line_user_or_wrong_status_cannot_confirm(line_ticket):
    assert "ไม่พบใบงาน" in reporter_notify.handle_confirm("U-someone-else", line_ticket["ticket_id"], "yes")
    assert _reload(line_ticket["db"], line_ticket["ticket_id"]).status == "resolved"
    reporter_notify.handle_confirm(line_ticket["uid"], line_ticket["ticket_id"], "yes")
    assert "สถานะ" in reporter_notify.handle_confirm(line_ticket["uid"], line_ticket["ticket_id"], "no")
    assert _reload(line_ticket["db"], line_ticket["ticket_id"]).status == "closed"


def test_webhook_routes_confirm_postback(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "_line_request_trusted", lambda *a: True)
    monkeypatch.setattr(main, "_claim_line_event", lambda *_: True)
    monkeypatch.setattr(main, "_handle_line_confirm", lambda *args: calls.append(args))
    monkeypatch.setattr(main, "_process_line_text", lambda *args: calls.append(("text",) + args))
    monkeypatch.setattr(main, "_LINE_EXECUTOR", type("Now", (), {"submit": staticmethod(lambda fn, *a: fn(*a))})())
    event = {"type": "postback", "replyToken": "rt", "source": {"type": "user", "userId": "U1"},
             "postback": {"data": "action=confirm_fix&ticket=TK-1&answer=no", "displayText": "ยังมีปัญหา"}}
    with TestClient(main.app) as client:
        r = client.post("/api/line/webhook", json={"events": [event]})
    assert r.status_code == 200 and r.json()["processed"] == 1
    assert calls == [("U1", "rt", "TK-1", "no")]


def test_status_change_event_queues_reporter_notice(monkeypatch):
    seen = []
    monkeypatch.setattr(main.httpx, "post", lambda *a, **k: None)
    monkeypatch.setattr(reporter_notify, "notify_status", lambda tid, status: seen.append((tid, status)))
    main._notify_n8n("ticket.status_changed", {"ticket_id": "TK-7", "to_status": "assigned"})
    main._notify_n8n("ticket.created", {"ticket_id": "TK-8"})
    main._flush_notifications()
    assert seen == [("TK-7", "assigned")]


def test_still_broken_alerts_assigned_technician(monkeypatch):
    from types import SimpleNamespace
    sent = []
    monkeypatch.setattr(reporter_notify, "send_line_push", lambda to, text: sent.append((to, text)) or True)
    tech = SimpleNamespace(line_push_id="U-tech")
    db = SimpleNamespace(get=lambda model, pk: tech if pk == 7 else None)
    ticket = SimpleNamespace(assigned_user_id=7, ticket_id="TK-5", title="จอไม่ติด")
    assert reporter_notify._alert_assigned_tech(db, ticket) is True
    assert sent[0][0] == "U-tech" and "TK-5" in sent[0][1]
    assert reporter_notify._alert_assigned_tech(db, SimpleNamespace(assigned_user_id=None, ticket_id="X", title="")) is False
