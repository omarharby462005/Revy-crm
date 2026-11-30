import logging
import os
import re
from collections.abc import Callable
from datetime import datetime, timezone

from pydantic import ValidationError
from graph.graph import get_agent_graph
from graph.response import AgentResponse
from graph.state import AgentState
from notification_center import send_production_alert
from schemas.crm_request import CRMAttachment, ChatExchange, CRMRequest
from schemas.incoming_message import IncomingMessage
from services.messaging.client_service import ClientService
from services.shared.crm_client import CRMResult, send_crm_request
from utils.text_utils import detect_language_fallback

logger = logging.getLogger(__name__)
PLATFORM_MAPPING = {1: "Facebook", 2: "whatsapp"}
FALLBACK_REPLY = "عذرًا، حدث خطأ غير متوقع. يرجى المحاولة مرة أخرى بعد لحظات."


def _media_reply(attachments: list[CRMAttachment]) -> str:
    types = {item.type for item in attachments}
    if types == {"audio"}:
        received = "تم استلام رسالتك الصوتية يا فندم."
    elif types == {"image"}:
        received = "تم استلام الصورة يا فندم."
    else:
        received = "تم استلام المرفقات يا فندم."
    return f"{received} ممكن تبعت استفسارك في رسالة نصية عشان أقدر أساعدك؟"


def _deliver_reply(reply: str, send_reply: Callable[[str], bool] | None) -> str | None:
    """Return the reply to record, or None if the platform did not confirm it.

    With no callback, retain compatibility with existing direct run_agent callers.
    Ownership errors from the worker callback must propagate.
    """
    if not reply or not reply.strip():
        return None
    if send_reply is None:
        return reply
    if send_reply(reply):
        logger.info("[run_agent] Customer reply sent before chat sync (booking may already be synced)")
        return reply
    logger.warning("[run_agent] Customer reply delivery not confirmed")
    return None


def _valid_phone_number(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"\+[1-9][0-9]{1,14}", value) is not None


def run_agent(
    message: IncomingMessage,
    *,
    crm_attachments: list[CRMAttachment] | None = None,
    send_reply: Callable[[str], bool] | None = None,
    resolve_phone_number: Callable[[str], str | None] | None = None,
) -> str:
    client_service = ClientService(platform_id=message.platform_id, page_id=message.page_id, sender_id=message.sender_id)
    state = None
    whatsapp_phone = None
    pending_media = []
    history = []
    media_only = bool(crm_attachments) and not (message.text or "").strip()
    try:
        client = client_service.get_or_create_client()
        history = client_service.get_chat_history(limit=8)
        crm_state = client_service.get_crm_state()
        pending_media = crm_state.get("pending_media_exchanges") or []
        state = _build_state(message, client, history, crm_state)

        # Resolve once when there is no valid stored WhatsApp phone.
        if message.platform_id == 2:
            stored_phone = state.get("phone_number")
            if _valid_phone_number(stored_phone):
                whatsapp_phone = stored_phone
            elif resolve_phone_number is not None:
                try:
                    resolved = resolve_phone_number(message.sender_id)
                    if _valid_phone_number(resolved):
                        whatsapp_phone = resolved
                        logger.info("[CRM PHONE] WhatsApp phone resolved successfully")
                    else:
                        logger.warning("[CRM PHONE] WhatsApp phone unavailable; will retry on next turn")
                except Exception as exc:
                    logger.warning("[CRM PHONE] WhatsApp lookup failed | error_type=%s", type(exc).__name__)
            else:
                logger.warning("[CRM PHONE] WhatsApp phone resolver not configured")
            state["phone_number"] = whatsapp_phone

        if media_only:
            reply = _media_reply(crm_attachments)
            result = {**state, "response": reply, "last_bot_message": reply}
        else:
            result = {**state, **get_agent_graph().invoke(state)}
    except Exception as exc:
        logger.exception("[run_agent] Agent processing failed")
        send_production_alert(subject="Agent Processing Failure", body_or_error=exc, context={"page_id": message.page_id, "platform": message.platform_name})
        if state is None:
            if crm_attachments:
                raise  # Leave queued data recoverable if the client could not be loaded.
            _deliver_reply(FALLBACK_REPLY, send_reply)
            return FALLBACK_REPLY
        result = {**state, "response": FALLBACK_REPLY, "last_bot_message": FALLBACK_REPLY}

    # Preserve the known WhatsApp number if the graph omits or clears it.
    # Keep existing behavior for a valid phone explicitly supplied by the graph.
    if message.platform_id == 2 and not _valid_phone_number(result.get("phone_number")):
        result["phone_number"] = whatsapp_phone

    conversation_id = f"{message.platform_id}:{message.page_id}:{message.sender_id}"
    recorded_at = datetime.now(timezone.utc)
    booking = result.get("booking_request")

    # A booking is a side effect: never announce success before the CRM result.
    if booking:
        crm_synced = _sync_crm(result, recorded_at, crm_attachments, pending_media, history, conversation_id=conversation_id, platform_id=message.platform_id)
        response = AgentResponse.from_result(result)
        reply = response.response or ""
        delivered_reply = _deliver_reply(reply, send_reply)
    else:
        # Ordinary conversation: deliver the response before calling the CRM.
        if media_only:
            reply = result.get("response") or ""
        else:
            response = AgentResponse.from_result(result)
            reply = response.response or ""
        delivered_reply = _deliver_reply(reply, send_reply)
        result["response"] = delivered_reply
        crm_synced = _sync_crm(result, recorded_at, crm_attachments, pending_media, history, conversation_id=conversation_id, platform_id=message.platform_id)

    if media_only:
        logger.info("[run_agent] Media-only exchange | attachments=%d | crm_synced=%s", len(crm_attachments), crm_synced)
    else:
        logger.info("[run_agent] Completed | intent=%s usage=%s", response.intent, response.usage)
    _save_exchange(client_service, client, message, result, delivered_reply, recorded_at, crm_attachments, pending_media, crm_synced)
    return reply


def _build_state(message: IncomingMessage, client, history: list, crm_state: dict) -> AgentState:
    # The graph sees only textual history, not Base64 or media metadata.
    text_history = [
        {k: v for k, v in item.items() if k in {"user", "lead", "bot", "timestamp"}}
        for item in history
        if (item.get("lead") or item.get("user") or item.get("bot"))
    ]
    return {
        "page_id": message.page_id,
        "sender_id": message.sender_id,
        "platform_id": message.platform_id,
        "platform_name": message.platform_name or str(message.platform_id),
        "user_message": message.text or "",
        "summary": client.summary or "",
        "last_bot_message": client.last_bot_reply or "",
        "chat_history": text_history,
        "phone_number": crm_state.get("phone_number"),
        "has_previous_booking": crm_state.get("has_previous_booking", False),
        "booking_description": crm_state.get("booking_description"),
    }


def _sync_crm(result: AgentState, recorded_at: datetime, attachments: list[CRMAttachment] | None, pending_media: list[dict], history: list[dict], *, conversation_id: str, platform_id: int) -> bool:
    phone_number = result.get("phone_number")
    booking = result.get("booking_request")
    platform = PLATFORM_MAPPING.get(platform_id)
    if platform is None:
        logger.warning("[CRM SYNC] Skipped | reason=unsupported_platform | platform_id=%s", platform_id)
        if booking:
            _apply_booking_result(result, booking, {"outcome": "configuration_error"})
        return False
    if not phone_number:
        logger.warning("[CRM SYNC] Skipped | reason=missing_phone_number")
        if booking:
            _apply_booking_result(result, booking, {"outcome": "configuration_error"})
        return False
    exchanges = []
    # Pending turns contain inline files; they override reference-only history.
    # Normalize timestamps to the same string used by ClientService.
    merged = {item.get("timestamp"): item for item in [*history, *pending_media]}
    for exchange in merged.values():
        try:
            exchanges.append(ChatExchange(
                lead=exchange.get("lead", exchange.get("user", "")),
                bot=exchange.get("bot"), timestamp=exchange.get("timestamp"),
                attachments=exchange.get("attachments") or None,
            ))
        except ValidationError:
            logger.warning("[run_agent] Skipping an invalid stored CRM history entry")
            if exchange.get("attachments"):
                # Do not report successful sync and clear pending media if it was invalid.
                if booking:
                    _apply_booking_result(result, booking, {"outcome": "configuration_error"})
                return False
    try:
        exchanges.sort(key=lambda item: item.timestamp)
        exchanges.append(ChatExchange(
            lead=result.get("user_message") or "",
            bot=None if booking else result.get("response") or None,
            timestamp=recorded_at, attachments=attachments or None,
        ))
        request = CRMRequest(
            conversation_id=conversation_id,
            platform=platform,
            phone_number=phone_number, chat_history=exchanges,
            has_previous_booking=result.get("has_previous_booking", False),
            booking_description=result.get("booking_description"),
            type_booking=booking["type"] if booking else None,
            start_time=booking["starttime"] if booking else None,
            date=booking["date"] if booking else None,
        )
    except ValidationError:
        logger.warning("[run_agent] CRM payload failed validation")
        if booking:
            _apply_booking_result(result, booking, {"outcome": "configuration_error"})
        return False
    try:
        crm_result = send_crm_request(request, endpoint=os.getenv("REVY_CRM_BOOKING_ENDPOINT", ""), token=os.getenv("REVY_CRM_BOOKING_TOKEN", ""))
    except Exception:
        logger.exception("[run_agent] Unexpected CRM request error")
        crm_result = {"outcome": "unknown"}
    outcome = crm_result.get("outcome")
    if outcome in {"accepted", "scheduled"}:
        logger.info("[CRM SYNC] Success | outcome=%s", outcome)
    else:
        logger.warning("[run_agent] CRM request outcome=%s http_status=%s", outcome, crm_result.get("http_status"))
    if booking:
        _apply_booking_result(result, booking, crm_result)
    # Pending booking is not proof that attachments were durably stored.
    return outcome in {"accepted", "scheduled"}


def _apply_booking_result(result: AgentState, booking: dict, crm_result: CRMResult) -> None:
    outcome = crm_result.get("outcome")
    booking_id = crm_result.get("id")
    appointment = f"{booking['type']} at {booking['date']} {booking['starttime']} (Africa/Cairo)"
    status_note = None
    result["booking_data"] = booking
    result["booking_reference"] = None
    result["booking_saved"] = None
    if outcome == "scheduled" and type(booking_id) is int and booking_id > 0:
        reference = str(booking_id)
        result["booking_saved"] = True
        result["booking_reference"] = reference
        result["has_previous_booking"] = True
        result["booking_description"] = (booking.get("description") or "").strip() or appointment
        status_note = f"CRM confirmed {appointment}. Booking ID {reference}."
        arabic = f"تم تأكيد موعدك مع فريق المبيعات. رقم الحجز {reference}."
        english = f"Your appointment with our sales team is confirmed. Booking ID {reference}."
    elif outcome in {"rejected", "configuration_error"}:
        result["booking_saved"] = False
        arabic = "ماقدرناش نسجّل الموعد حاليًا."
        english = "We couldn't schedule the appointment."
    elif crm_result.get("status") == "pending":
        status_note = f"CRM received the request for {appointment}. Pending confirmation. Avoid resubmitting it."
        arabic = "الـCRM استلم طلب الموعد، وهو في انتظار التأكيد."
        english = "We've received your appointment request. It's awaiting confirmation."
    else:
        status_note = f"CRM outcome is unknown for {appointment}. Avoid resubmitting the same request."
        arabic = "مقدرتش أتحقق من حالة الموعد. ممكن طلبك يكون وصل بالفعل."
        english = "I couldn't verify the appointment status. Your request may already have reached us."
    reply = detect_language_fallback(result.get("user_message") or "", arabic=arabic, default=english)
    result["response"] = reply
    result["last_bot_message"] = reply
    if status_note:
        result["summary"] = f"{result.get('summary') or ''}\n{status_note}".strip()


def _save_exchange(client_service, client, message, result, reply, recorded_at, attachments, pending_media, crm_synced) -> None:
    try:
        user_message = message.text or ""
        bot_reply = reply
        attachment_data = [item.model_dump(exclude_none=True) for item in attachments or []]
        attachment_refs = [item.reference() for item in attachments or []]
        if crm_synced:
            pending_media = []
        elif attachment_data:
            pending_media = [*pending_media, {
                "lead": user_message, "bot": bot_reply,
                "timestamp": recorded_at.isoformat(), "attachments": attachment_data,
            }]
        client_service.save_chat_exchange(
            user_message=user_message, bot_reply=bot_reply,
            summary=result.get("summary") or client.summary,
            crm_attachments=attachment_refs, recorded_at=recorded_at,
            crm_state={
                "phone_number": result.get("phone_number"),
                "has_previous_booking": result.get("has_previous_booking", False),
                "booking_description": result.get("booking_description"),
                "pending_media_exchanges": pending_media,
            },
        )
    except Exception:
        logger.exception("[run_agent] save_chat_exchange failed | sender_id=%s", message.sender_id)
        # Retry only media-only turns. Do not change existing booking retry behavior.
        if attachments and not (message.text or "").strip():
            raise
