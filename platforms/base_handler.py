import logging


logger = logging.getLogger(__name__)


class BaseHandler:
    """المنطق المشترك بين المنصات. كل منصة (فيسبوك، WAHA) بترث منه وتنفّذ الإرسال والتنزيل."""

    platform_id = None

    def __init__(self, page):
        self.page = page
        self.page_id = page.page_id
        self.token = page.token

    def prepare(self, message) -> tuple[str, str]:
        text = (message.text or "").strip()
        if message.type == "text" and text:
            return "agent_text", text
        return "immediate", "ممكن تبعت استفسارك في رسالة نصية؟"

    # ── abstract interface: كل هاندلر لازم يعمل override ────────────────────────

    def download_media(self, media: dict, media_type: str = "media") -> bytes | None:
        raise NotImplementedError

    def send(self, recipient_id: str, text: str):
        raise NotImplementedError

    def send_typing(self, recipient_id: str):
        raise NotImplementedError

    def send_image(self, recipient_id: str, file_bytes: bytes, filename: str, mime_type: str):
        raise NotImplementedError

    def send_file(self, recipient_id: str, file_bytes: bytes, filename: str, mime_type: str):
        raise NotImplementedError

    def parse_message(self, payload, page_id):
        raise NotImplementedError

    # ── comment-related interface (Facebook only, WAHA can ignore) ────────────

    def reply_to_comment(self, comment_id: str, static_message: str):
        raise NotImplementedError

    def react_to_comment(self, comment_id: str):
        raise NotImplementedError

    def send_private_reply(self, page_id, token: str, comment_id: str, text: str):
        raise NotImplementedError

    def handle_comment(self, comment_id: str, page_id: str):
        raise NotImplementedError
