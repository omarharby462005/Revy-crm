from enum import Enum

from pydantic import BaseModel, Field


class IntentType(str, Enum):
    BOOKING = "booking"
    SALES = "sales"
    DIRECT = "direct"
    MAINTENANCE = "maintenance"


class IntentResponse(BaseModel):
    intent: IntentType = Field(
        ...,
        description=(
            "Classify the current message using the conversation context. "
            "Use booking for requests to schedule a sales call or meeting "
            "and for replies that provide details for an ongoing booking. "
            "Use sales for questions about Revy's projects, services, features, or current ads. "
            "Use maintenance for maintenance or repair requests. "
            "Use direct for greetings and general conversation."
        ),
    )
    is_advertising_query: bool = Field(
        ...,
        strict=True,
        description=(
            "True only for a sales question about Revy's ads, current offers, "
            "services Revy is focusing on now, or a clear follow-up on those "
            "topics. False for general catalogue questions and non-sales intents."
        ),
    )
    list_all_advertised_services: bool = Field(
        ...,
        strict=True,
        description=(
            "True when the customer wants an overview or full list of Revy's "
            "currently advertised or featured services. False for questions "
            "about a specific service, an individual ad, or any other intent."
        ),
    )
