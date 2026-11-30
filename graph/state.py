from typing import Any, Optional, TypedDict

from schemas.intent import IntentType


class AgentState(TypedDict, total=False):

    # =========================
    # Platform
    # =========================
    page_id: Optional[str]
    sender_id: Optional[str]
    platform_id: Optional[int]
    platform_name: Optional[str]

    # =========================
    # Conversation
    # =========================
    user_message: str
    response: Optional[str]
    chat_history: Optional[list[dict[str, Any]]]
    summary: Optional[str]
    last_bot_message: Optional[str]

    # =========================
    # Routing
    # =========================
    intent: Optional[IntentType]
    is_advertising_query: bool
    list_all_advertised_services: bool
    advertised_service_ids: list[int]

    # =========================
    # Booking
    # =========================
    phone_number: Optional[str]
    has_previous_booking: bool
    booking_description: Optional[str]
    booking_request: Optional[dict[str, Any]]
    booking_data: Optional[dict[str, Any]]
    booking_reference: Optional[str]
    booking_saved: Optional[bool]

    # =========================
    # Usage
    # =========================
    intent_usage: Optional[dict[str, Any]]
    booking_usage: Optional[dict[str, Any]]
    sales_usage: Optional[dict[str, Any]]
    direct_usage: Optional[dict[str, Any]]
