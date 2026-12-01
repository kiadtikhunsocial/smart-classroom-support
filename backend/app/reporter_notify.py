# ── แผนที่ไฟล์ ──────────────────────────────────────────────
# หน้าที่      : แจ้งผู้แจ้งซ่อมทาง LINE เมื่อสถานะใบงานเปลี่ยน (Blueprint §25)
#                และ Workflow C (§26.3): ซ่อมเสร็จ → ปุ่ม [ใช้งานได้แล้ว] / [ยังมีปัญหา]
# ถูกเรียกจาก  : main (_notify_n8n, LINE webhook postback), dispatch (มอบงานอัตโนมัติ)
# เชื่อมต่อไป  : line_bot, ticket_state, ticket_rating_invite, ตาราง repair_tickets / ticket_updates
# env ที่อ่าน  : -
# ภาพรวมระบบ  : docs/SYSTEM_MAP.md
# ─────────────────────────────────────────────────────────
"""Tell the original LINE reporter what happened to their ticket.

Only tickets created from a verified LINE conversation carry line_user_id, so a
reporter is never guessed from a phone number or name. Delivery failures are
logged and never affect the ticket. The reporter is not told about changes they
made themselves (author_role "reporter").
"""
import logging
from datetime import datetime, timezone
from urllib.parse import parse_qsl

from sqlalchemy import select

from app.line_bot import send_line_push, send_line_push_message
from app.models import RepairTicket, SessionLocal, TicketUpdate

logger = logging.getLogger(__name__)

CONFIRM_ACTION = "confirm_fix"

# closed is covered by the rating invitation (ticket_rating_invite), new by the receipt
# sent when the ticket is created, resolved by the confirmation buttons below.
_STATUS_TEXT = {
    "assigned": "👷 ใบงาน {tid} มีเจ้าหน้าที่รับผิดชอบแล้วค่ะ{who}",
    "in_progress": "🔧 เจ้าหน้าที่{who} เริ่มดำเนินการใบงาน {tid} แล้วค่ะ",
    "waiting_parts": "⏳ ใบงาน {tid} กำลังรออะไหล่ค่ะ จะแจ้งให้ทราบเมื่อดำเนินการต่อ{note}",
    "pending": "⏳ ใบงาน {tid} รอดำเนินการ (อะไหล่/หน่วยงานภายนอก) ค่ะ{note}",
    "waiting_user": "📝 ใบงาน {tid} ต้องการข้อมูลหรือการทดสอบจากคุณค่ะ{note}\n"
                    "ตอบกลับในแชตนี้ หรือพิมพ์ 'ติดต่อเจ้าหน้าที่' ได้เลยค่ะ",
    "cancelled": "❌ ใบงาน {tid} ถูกยกเลิกค่ะ{note}\nหากยังมีปัญหา แจ้งซ่อมใหม่ได้ทุกเมื่อค่ะ",
}


def _latest_update(db, ticket: RepairTicket, status: str):
    return db.execute(
        select(TicketUpdate)
        .where(TicketUpdate.ticket_id == ticket.id, TicketUpdate.to_status == status)
        .order_by(TicketUpdate.id.desc()).limit(1)
    ).scalar_one_or_none()


def confirm_message(ticket_id: str) -> dict:
    """LINE confirm template with the two Workflow C buttons (postback, verified on receipt).
    A template stays tappable in the chat history while the reporter tests the device,
    unlike quick-reply buttons which vanish when the next message arrives."""
    def button(label: str, answer: str) -> dict:
        return {"type": "postback", "label": label, "displayText": label,
                "data": f"action={CONFIRM_ACTION}&ticket={ticket_id}&answer={answer}"}
    text = (f"✅ เจ้าหน้าที่แจ้งว่าซ่อมใบงาน {ticket_id} เสร็จแล้วค่ะ\n"
            "ลองใช้งานอุปกรณ์ แล้วกดยืนยันผลด้านล่างนะคะ")
    return {
        "type": "template",
        "altText": f"ซ่อมใบงาน {ticket_id} เสร็จแล้ว — กรุณายืนยันผล",
        "template": {"type": "confirm", "text": text[:240],
                     "actions": [button("ใช้งานได้แล้ว", "yes"), button("ยังมีปัญหา", "no")]},
    }


def status_message(db, ticket: RepairTicket, status: str) -> dict | None:
    """Message for the reporter about `status`, or None when nothing should be sent."""
    if status == "resolved":
        return confirm_message(ticket.ticket_id)
    template = _STATUS_TEXT.get(status)
    if not template:
        return None
    upd = _latest_update(db, ticket, status)
    note = (upd.note or "").strip() if upd else ""
    return {"type": "text", "text": template.format(
        tid=ticket.ticket_id,
        who=f" ({ticket.assigned_to})" if ticket.assigned_to else "",
        note=f"\nหมายเหตุ: {note[:300]}" if note else "",
    )}


def notify_status(ticket_id: str, status: str) -> bool:
    """Push the status message to the ticket's LINE reporter. Safe to call from any thread."""
    try:
        with SessionLocal() as db:
            ticket = db.execute(
                select(RepairTicket).where(RepairTicket.ticket_id == ticket_id)
            ).scalar_one_or_none()
            if not ticket or not ticket.line_user_id or ticket.status != status:
                return False  # no LINE reporter, or the ticket already moved on
            upd = _latest_update(db, ticket, status)
            if upd and upd.author_role == "reporter":
                return False  # the reporter did this themselves
            message = status_message(db, ticket, status)
            if not message:
                return False
            return bool(send_line_push_message(ticket.line_user_id, message))
    except Exception:
        logger.exception("Could not notify LINE reporter of ticket %s (%s)", ticket_id, status)
        return False


def parse_confirm_postback(data: str) -> tuple[str, str] | None:
    """(ticket_id, 'yes'|'no') for a Workflow C button, else None."""
    fields = dict(parse_qsl(data or ""))
    if fields.get("action") != CONFIRM_ACTION:
        return None
    ticket_id, answer = fields.get("ticket", "").strip(), fields.get("answer", "")
    if not ticket_id or len(ticket_id) > 32 or answer not in ("yes", "no"):
        return None
    return ticket_id, answer


def handle_confirm(line_user_id: str, ticket_id: str, answer: str) -> str:
    """Apply the reporter's answer: yes → closed (then rating invite), no → back to in_progress.
    Returns the reply text for the reporter."""
    from app.main import _STATUS_LABEL_TH, _notify_status_changed, write_audit
    from app.ticket_rating_invite import invite_staff_rating
    from app.ticket_state import apply_transition

    with SessionLocal() as db:
        ticket = db.execute(
            select(RepairTicket).where(RepairTicket.ticket_id == ticket_id).with_for_update()
        ).scalar_one_or_none()
        if not ticket or not line_user_id or ticket.line_user_id != line_user_id:
            db.rollback()
            return "ไม่พบใบงานนี้ในบัญชี LINE ของคุณค่ะ"
        if ticket.status != "resolved":
            db.rollback()
            label = _STATUS_LABEL_TH.get(ticket.status, ticket.status)
            return f"ใบงาน {ticket_id} ตอนนี้อยู่ในสถานะ \"{label}\" แล้วค่ะ"
        if answer == "yes":
            ticket.closed_at = datetime.now(timezone.utc)
            apply_transition(db, ticket, "closed", author_name="ผู้แจ้ง (LINE)", author_role="reporter",
                             note="ผู้แจ้งยืนยันว่าใช้งานได้แล้ว (LINE)")
            reply = f"ขอบคุณค่ะ ปิดใบงาน {ticket_id} เรียบร้อยแล้ว 🙏"
        else:
            ticket.resolved_at = None
            apply_transition(db, ticket, "in_progress", author_name="ผู้แจ้ง (LINE)", author_role="reporter",
                             note="ผู้แจ้งแจ้งว่ายังมีปัญหา (LINE) — ส่งกลับให้เจ้าหน้าที่ดำเนินการต่อ")
            reply = (f"รับทราบค่ะ ส่งใบงาน {ticket_id} กลับให้เจ้าหน้าที่ดำเนินการต่อแล้ว\n"
                     "ถ้าต้องการเล่าอาการเพิ่ม พิมพ์ในแชตนี้ได้เลยค่ะ")
        write_audit(db, action="ticket_close" if answer == "yes" else "ticket_reopen",
                    entity_type="ticket", entity_id=ticket.ticket_id,
                    old_value={"status": "resolved"},
                    new_value={"status": ticket.status, "via": "line_reporter_confirm"})
        db.commit()
        _notify_status_changed(ticket, "resolved")
        if answer == "yes":
            invite_staff_rating(db, ticket)
        else:
            _alert_assigned_tech(db, ticket)
        return reply


def _alert_assigned_tech(db, ticket: RepairTicket) -> bool:
    """[ยังมีปัญหา] → tell the technician directly (works even when the n8n group alert is down)."""
    from app.models import User
    try:
        tech = db.get(User, ticket.assigned_user_id) if ticket.assigned_user_id else None
        if not tech or not tech.line_push_id:
            return False
        return bool(send_line_push(tech.line_push_id,
                                   f"🔁 ผู้แจ้งแจ้งว่าใบงาน {ticket.ticket_id} ยังมีปัญหา\n"
                                   f"เรื่อง: {ticket.title}\nงานกลับมาที่ \"กำลังดำเนินการ\" แล้ว"))
    except Exception:
        logger.exception("Could not alert technician about reopened ticket %s", ticket.ticket_id)
        return False
