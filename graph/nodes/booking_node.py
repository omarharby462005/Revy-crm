"""Collect and validate sales booking details for the agent runner."""

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from graph.prompts.booking_prompt import BOOKING_SYSTEM_PROMPT
from graph.state import AgentState
from llm.llm import get_gemini
from schemas.booking import BookingReply, BookingRequest
from services.messaging.client_service import ClientService
from utils.history_utils import get_chat_history
from utils.llm_utils import extract_token_usage
from utils.phone_utils import normalize_phone, resolve_supplied_phone
from utils.text_utils import detect_language_fallback
from utils.timeutils import now_local


logger = logging.getLogger(__name__)


def booking_node(state: AgentState) -> AgentState:
    """Return the conversation reply or a booking request ready to send."""
    user_message = state.get("user_message") or ""
    summary = state.get("summary") or ""
    saved_phone = normalize_phone(state.get("phone_number"))
    phone_number = saved_phone
    has_previous_booking = state.get("has_previous_booking", False)
    booking_description = state.get("booking_description")
    booking_request = None
    reply = None
    usage = {}
    arabic = "حصلت مشكلة مؤقتة أثناء معالجة طلب الحجز."
    english = "A temporary issue occurred while processing your booking request."

    try:
        client_service = ClientService(
            platform_id=state.get("platform_id"),
            page_id=state.get("page_id"),
            sender_id=state.get("sender_id"),
        )
        history, recent_history = get_chat_history(state, client_service)
        logger.info("[BOOKING] Processing message | history=%d", len(history))

        cairo = ZoneInfo("Africa/Cairo")
        now = now_local()
        current_time = now.strftime("%Y-%m-%d %H:%M:%S %Z")
        context = f"""Summary:
{summary or "None"}

Last Bot Message:
{state.get("last_bot_message") or "None"}

Recent Exchanges:
{recent_history or "None"}

Saved Contact Number:
{phone_number or "None"}

Current Time:
{current_time}
Timezone: {getattr(now.tzinfo, "key", None) or now.tzname() or "Unknown"}

CURRENT USER MESSAGE:
{user_message}"""

        messages = [
            SystemMessage(content=BOOKING_SYSTEM_PROMPT),
            HumanMessage(content=context),
        ]
        llm = get_gemini().bind_tools(
            [BookingRequest, BookingReply],
            tool_choice="any",
        )
        response = llm.invoke(messages)
        usage = extract_token_usage(response) or {}

        tool_calls = response.tool_calls
        if len(tool_calls) != 1:
            logger.warning("[BOOKING] Expected one model tool call, got %d", len(tool_calls))
        else:
            call = tool_calls[0]
            if call["name"] == "BookingReply":
                conversation = BookingReply.model_validate(call["args"])
                reply = conversation.reply
                summary = conversation.summary
                phone_number = (
                    resolve_supplied_phone(conversation.phone_number, user_message) or phone_number
                )
            elif call["name"] == "BookingRequest":
                booking = BookingRequest.model_validate(call["args"])
                verified_phone = resolve_supplied_phone(
                    booking.phone_number, user_message, saved_phone=phone_number, history=history
                )
                if not verified_phone:
                    arabic = "ممكن تبعت رقم التليفون للتواصل؟"
                    english = "Could you share your contact number?"
                else:
                    phone_number = verified_phone
                    local_start = datetime.fromisoformat(f"{booking.date}T{booking.starttime}")
                    start_utc = local_start.replace(tzinfo=cairo).astimezone(timezone.utc)
                    roundtrip = start_utc.astimezone(cairo).replace(tzinfo=None)
                    if roundtrip != local_start or start_utc <= now.astimezone(timezone.utc):
                        arabic = "ممكن تختار يوم وساعة تانيين للموعد؟"
                        english = "Could you choose another appointment date and time?"
                    else:
                        booking_request = booking.model_dump()
                        booking_request["phone_number"] = phone_number
                        arabic = "تم استلام تفاصيل الموعد."
                        english = "I've received the appointment details."
            else:
                logger.warning("[BOOKING] Unexpected model tool call")
    except ValidationError:
        logger.warning("[BOOKING] Model returned invalid booking data")
    except Exception:
        logger.exception("[BOOKING] Could not process the conversation")

    if phone_number != saved_phone:
        has_previous_booking = False
        booking_description = None

    if reply is None:
        reply = detect_language_fallback(user_message, arabic=arabic, default=english)

    return {
        "response": reply,
        "summary": summary,
        "last_bot_message": reply,
        "phone_number": phone_number,
        "has_previous_booking": has_previous_booking,
        "booking_description": booking_description,
        "booking_request": booking_request,
        "booking_usage": usage,
    }
