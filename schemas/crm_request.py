"""Request and response schemas for Revy's unified Agent-to-CRM API."""

from datetime import date as CalendarDate
from typing import Annotated, Literal, Self

from pydantic import (
    AliasChoices,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


NonEmpty = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1)
]


class CRMAttachment(BaseModel):

    type: Literal["image", "audio"]
    media_id: NonEmpty
    filename: NonEmpty | None = None
    mime_type: NonEmpty | None = None
    data: NonEmpty | None = None

    @model_validator(mode="after")
    def validate_inline_file(self) -> Self:

        fields = (
            self.filename,
            self.mime_type,
            self.data
        )

        if any(v is not None for v in fields) and not all(
            v is not None for v in fields
        ):
            raise ValueError(
                "filename, mime_type and data must be supplied together"
            )

        return self

    def reference(self) -> dict:
        return {
            "type": self.type,
            "media_id": self.media_id
        }


class ChatExchange(BaseModel):

    lead: str = Field(
        validation_alias=AliasChoices("user", "lead")
    )

    bot: str | None = Field(
        default=None,
        description="Bot reply when available."
    )

    timestamp: AwareDatetime
    attachments: list[CRMAttachment] | None = None


class CRMRequest(BaseModel):

    """Payload for one incoming message once the customer phone is known."""

    model_config = ConfigDict(extra="forbid")

    # =========================
    # Conversation Identity
    # =========================

    conversation_id: str | None = None

    phone_number: str = Field(
        pattern=r"^\+[1-9][0-9]{1,14}$"
    )

    # =========================
    # Platform
    # =========================

    platform: Literal["whatsapp", "Facebook"]

    source: Literal["agent"] = "agent"

    # =========================
    # Conversation History
    # =========================

    chat_history: list[ChatExchange]

    # =========================
    # Booking
    # =========================

    has_previous_booking: bool = Field(strict=True)

    booking_description: NonEmpty | None = None

    type_booking: Literal["call", "meeting"] | None = None

    start_time: Annotated[
        str,
        Field(
            pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$",
            description="HH:MM in Cairo time."
        )
    ] | None = None

    date: Annotated[
        str,
        Field(
            pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
            description="The appointment date in Cairo."
        )
    ] | None = None

    # =========================
    # Validators
    # =========================

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str | None) -> str | None:

        if value is not None:
            CalendarDate.fromisoformat(value)

        return value

    @model_validator(mode="after")
    def validate_booking_fields(self) -> Self:

        new_booking_fields = (
            self.type_booking,
            self.start_time,
            self.date
        )

        fields_provided = sum(
            value is not None
            for value in new_booking_fields
        )

        if 0 < fields_provided < len(new_booking_fields):
            raise ValueError(
                "type_booking, start_time and date "
                "must be provided together."
            )

        if self.has_previous_booking != (
            self.booking_description is not None
        ):
            raise ValueError(
                "booking_description must be provided "
                "exactly when has_previous_booking is true."
            )

        return self


class CRMResponse(BaseModel):

    status: str | None = None

    id: Annotated[
        int,
        Field(strict=True, gt=0)
    ] | None = None