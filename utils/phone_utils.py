"""Normalize and verify phone numbers supplied during a booking."""

import os
import re
from collections.abc import Iterable, Mapping
from typing import Any


PHONE_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
PHONE_IN_TEXT = re.compile(r"(?<![\d+])(?:\+[ \t(]*)?[0-9](?:[ \t().-]*[0-9]){1,16}(?!\d)")


def normalize_phone(value: str | None) -> str | None:
    """Format a local or international number for the CRM."""
    if not value:
        return None

    number = re.sub(r"[\s().-]+", "", value.translate(PHONE_DIGITS))
    calling_code = os.getenv("REVY_PHONE_CALLING_CODE", "").strip().removeprefix("+")
    national_prefix = os.getenv("REVY_PHONE_NATIONAL_PREFIX", "").strip()

    if number.startswith("00"):
        number = "+" + number[2:]

    if calling_code:
        international_prefix = f"+{calling_code}"
        if number.startswith(international_prefix):
            national_number = number.removeprefix(international_prefix)
            number = international_prefix + national_number.removeprefix(national_prefix)
        elif re.fullmatch(r"[0-9]+", number):
            number = international_prefix + number.removeprefix(national_prefix)

    return number if re.fullmatch(r"\+[1-9][0-9]{1,14}", number) else None


def _contains_phone(text: str, phone_number: str) -> bool:
    return any(
        normalize_phone(match.group()) == phone_number
        for match in PHONE_IN_TEXT.finditer(text.translate(PHONE_DIGITS))
    )


def resolve_supplied_phone(
    value: str | None,
    user_message: str,
    *,
    saved_phone: str | None = None,
    history: Iterable[Mapping[str, Any]] = (),
) -> str | None:
    """Verify the selected number against the available customer-provided sources."""
    phone_number = normalize_phone(value)
    if phone_number and (
        phone_number == saved_phone
        or _contains_phone(user_message, phone_number)
        or any(
            _contains_phone(exchange.get("lead") or exchange.get("user") or "", phone_number)
            for exchange in history
        )
    ):
        return phone_number
    return None
