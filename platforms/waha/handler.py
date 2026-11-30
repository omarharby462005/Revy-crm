import base64
import logging
import os
import re

from urllib.parse import urlparse, quote

from notification_center import send_production_alert
from platforms import http_client
from platforms.base_handler import BaseHandler
from platforms.http_client import safe_post
from platforms.waha.instance_resolver import resolve_base_url

logger = logging.getLogger(__name__)


class WahaHandler(BaseHandler):
    platform_id = 2

    def __init__(self, page):
        super().__init__(page)

        self.base_url = resolve_base_url(
            getattr(page, "page_id", None)
        )

        self.session = "default"

        self.headers = {
            "Content-Type": "application/json",
            "X-Api-Key": os.environ.get("WAHA_API_KEY", ""),
        }

    @property
    def platform_name(self) -> str:
        try:
            return self.page.platform.name
        except AttributeError:
            return "WhatsApp"

    # ── HTTP Requests ─────────────────────────────────

    def _post(
        self,
        endpoint: str,
        payload: dict,
        alert: bool = True,
    ):
        return safe_post(
            f"{self.base_url}{endpoint}",
            label="WAHA",
            page_id=self.page_id,
            recipient_id=payload.get("chatId"),
            alert=alert,
            json=payload,
            headers=self.headers,
        )

    # ── Phone Number Resolution ───────────────────────

    def resolve_phone_number(
        self,
        sender_id: str,
    ) -> str | None:
        """
        Resolve a WhatsApp sender ID to an E.164 phone number.

        Supports:
            - @lid
            - @c.us
            - @s.whatsapp.net

        Returns:
            str: Valid international phone number.
            None: Phone number could not be resolved.
        """

        if not isinstance(sender_id, str):
            return None

        sender_id = sender_id.strip()

        if not sender_id:
            return None

        try:
            # Case 1: WhatsApp Linked ID
            if sender_id.endswith("@lid"):

                lid = sender_id.split("@", 1)[0]

                if not lid.isascii() or not lid.isdigit():
                    return None

                url = (
                    f"{self.base_url.rstrip('/')}/api/"
                    f"{quote(self.session, safe='')}/lids/"
                    f"{quote(lid, safe='')}"
                )

                logger.info(
                    "[WAHA PHONE] Resolving customer phone"
                )

                response = http_client.session.get(
                    url,
                    headers=self.headers,
                    timeout=(5, 10),
                    allow_redirects=False,
                )

                if response.status_code != 200:
                    logger.warning(
                        "[WAHA PHONE] Resolution failed | status=%s",
                        response.status_code,
                    )
                    return None

                data = response.json()

                if not isinstance(data, dict):
                    return None

                phone_id = data.get("pn")

            # Case 2: Sender ID contains the phone number
            elif sender_id.endswith(
                ("@c.us", "@s.whatsapp.net")
            ):
                phone_id = sender_id

            # Case 3: Unsupported sender ID
            else:
                logger.warning(
                    "[WAHA PHONE] Unsupported sender ID"
                )
                return None

            # Validate returned phone ID
            if not isinstance(phone_id, str):
                logger.warning(
                    "[WAHA PHONE] Phone number unavailable"
                )
                return None

            phone_id = phone_id.strip()

            if not phone_id:
                return None

            # Never use a Linked ID as a phone number
            if "@" in phone_id and not phone_id.endswith(
                ("@c.us", "@s.whatsapp.net")
            ):
                return None

            # Normalize phone number
            phone_number = phone_id.split("@", 1)[0]

            if not phone_number.startswith("+"):
                phone_number = f"+{phone_number}"

            # E.164 validation
            if not re.fullmatch(
                r"\+[1-9][0-9]{1,14}",
                phone_number,
            ):
                logger.warning(
                    "[WAHA PHONE] Invalid phone number format"
                )
                return None

            logger.info(
                "[WAHA PHONE] Customer phone resolved successfully"
            )

            return phone_number

        except Exception as exc:
            logger.warning(
                "[WAHA PHONE] Resolution error | type=%s",
                type(exc).__name__,
            )
            return None

    # ── Media Sending ─────────────────────────────────

    def _send_media(
        self,
        endpoint: str,
        recipient_id: str,
        file_bytes: bytes,
        filename: str,
        mime_type: str,
    ):
        return self._post(
            endpoint,
            {
                "session": self.session,
                "chatId": recipient_id,
                "file": {
                    "mimetype": mime_type,
                    "filename": filename,
                    "data": base64.b64encode(
                        file_bytes
                    ).decode("utf-8"),
                },
            },
        )

    # ── Text ──────────────────────────────────────────

    def send(
        self,
        recipient_id: str,
        text: str,
    ):
        if not text or not text.strip():
            return None

        logger.debug(
            "[WAHA SEND] to=%s",
            recipient_id,
        )

        return self._post(
            "/api/sendText",
            {
                "session": self.session,
                "chatId": recipient_id,
                "text": str(text),
            },
        )

    # ── Image ─────────────────────────────────────────

    def send_image(
        self,
        recipient_id: str,
        file_bytes: bytes,
        filename: str = "ticket.png",
        mime_type: str = "image/png",
    ):
        logger.debug(
            "[WAHA SEND IMAGE] to=%s file=%s",
            recipient_id,
            filename,
        )

        return self._send_media(
            "/api/sendImage",
            recipient_id,
            file_bytes,
            filename,
            mime_type,
        )

    # ── File ──────────────────────────────────────────

    def send_file(
        self,
        recipient_id: str,
        file_bytes: bytes,
        filename: str,
        mime_type: str = "application/pdf",
    ):
        logger.debug(
            "[WAHA SEND FILE] to=%s file=%s",
            recipient_id,
            filename,
        )

        return self._send_media(
            "/api/sendFile",
            recipient_id,
            file_bytes,
            filename,
            mime_type,
        )

    # ── Typing Indicator ──────────────────────────────

    def send_typing(
        self,
        recipient_id: str,
    ):
        logger.debug(
            "[WAHA TYPING] to=%s",
            recipient_id,
        )

        return self._post(
            "/api/startTyping",
            {
                "session": self.session,
                "chatId": recipient_id,
            },
            alert=False,
        )

    # ── Media Download ────────────────────────────────

    def _is_own_host(
        self,
        url: str,
    ) -> bool:
        """
        Check whether the media URL belongs
        to the configured WAHA instance.
        """

        return (
            urlparse(url).netloc
            == urlparse(self.base_url).netloc
        )

    def download_media(
        self,
        media: dict,
        media_type: str = "media",
    ):
        try:
            if not media:
                return None

            if media.get("data"):
                return base64.b64decode(
                    media["data"]
                )

            url = media.get("url")

            if not url:
                return None

            headers = None

            if self._is_own_host(url):
                headers = self.headers
            else:
                logger.warning(
                    "[WAHA DOWNLOAD] Media host differs "
                    "from base_url, sending without API key"
                )

            timeout = (
                (5, 30)
                if media_type in ("pdf", "voice")
                else (5, 15)
            )

            response = http_client.session.get(
                url,
                headers=headers,
                timeout=timeout,
            )

            response.raise_for_status()

            return response.content

        except Exception as e:
            logger.exception(
                "[WAHA %s DOWNLOAD ERROR]",
                media_type.upper(),
            )

            send_production_alert(
                subject=(
                    f"WAHA Media Download Error ({media_type})"
                ),
                body_or_error=e,
                context={
                    "page_id": self.page_id,
                    "media_type": media_type,
                },
            )

            return None

    # ── Message Parsing ───────────────────────────────

    def parse_message(
        self,
        payload,
        page_id,
    ):
        from platforms.waha.parser import parse_waha_message

        return parse_waha_message(
            payload,
            page_id,
            platform_id=self.platform_id,
            platform_name=self.platform_name,
        )