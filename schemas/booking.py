from datetime import date as calendar_date
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class BookingReply(BaseModel):
    """Continue the conversation when a sales booking is not ready to submit."""

    reply: str = Field(
        ...,
        min_length=1,
        description=(
            "Reply naturally in the customer's language, using Egyptian Arabic "
            "for Arabic conversations. Ask for one missing detail at a time. "
            "Never invent booking details or claim a booking was confirmed."
        ),
    )
    summary: str = Field(
        ...,
        description=(
            "Update the cumulative conversation summary. Preserve known booking "
            "details and any previously reported booking outcome. Apply explicit "
            "customer corrections and leave missing details unspecified."
        ),
    )
    phone_number: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "A contact number explicitly provided by the customer in the latest "
            "message, in the format they provided. Null if absent or unclear."
        ),
    )


class BookingRequest(BaseModel):
    """Submit a clear request to schedule a sales call or meeting."""

    phone_number: str = Field(
        ...,
        min_length=1,
        description="The customer's phone number as provided or agreed to.",
    )
    date: str = Field(
        ...,
        pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
        description="The customer's proposed appointment date in Cairo time, formatted YYYY-MM-DD.",
    )
    starttime: str = Field(
        ...,
        pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$",
        description="The customer's proposed appointment time in Cairo, in 24-hour HH:MM format.",
    )
    type: Literal["call", "meeting"] = Field(
        ...,
        description="The booking type the customer requested.",
    )
    description: str | None = Field(
        default=None,
        description="Optional sales discussion details supplied by the customer.",
    )

    @field_validator("date")
    @classmethod
    def validate_calendar_date(cls, value: str) -> str:
        return calendar_date.fromisoformat(value).isoformat()
