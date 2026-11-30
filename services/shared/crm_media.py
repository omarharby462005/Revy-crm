"""Prepare original inbound files for the unified CRM JSON endpoint."""
import base64
import hashlib
import json
import logging
from pydantic import ValidationError
from schemas.crm_request import CRMAttachment

logger = logging.getLogger(__name__)
ATTACHMENT_TYPES = {"image": "image", "voice": "audio", "audio": "audio"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _file_format(content: bytes, media: dict, kind: str) -> tuple[str, str]:
    # Inspect common formats; never label every voice note as MP3.
    if kind == "image":
        if content.startswith(b"\xff\xd8\xff"):
            return "image/jpeg", "jpg"
        if content.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png", "png"
        if content.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif", "gif"
        if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
            return "image/webp", "webp"
    if kind == "audio":
        if content.startswith(b"OggS"):
            return "audio/ogg", "ogg"
        if content.startswith(b"RIFF") and content[8:12] == b"WAVE":
            return "audio/wav", "wav"
        if content.startswith(b"ID3"):
            return "audio/mpeg", "mp3"
        if content.startswith(b"#!AMR"):
            return "audio/amr", "amr"
        if content[4:8] == b"ftyp":
            return "audio/mp4", "m4a"
        if content.startswith(b"\x1a\x45\xdf\xa3"):
            return "audio/webm", "webm"
    hint = media.get("mimetype") or media.get("mime_type") or ""
    if isinstance(hint, str):
        hint = hint.split(";", 1)[0].strip().lower()
        formats = {
            "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
            "image/gif": "gif", "image/heic": "heic", "image/heif": "heif",
            "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/ogg": "ogg",
            "audio/opus": "opus", "audio/mp4": "m4a", "audio/aac": "aac",
            "audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "webm",
            "audio/amr": "amr", "audio/flac": "flac",
        }
        if hint in formats and hint.startswith(kind + "/"):
            return hint, formats[hint]
    # Common headerless MP3 frames, only after considering platform MIME.
    if kind == "audio" and len(content) >= 2 and content[0] == 0xff and (content[1] & 0xe0) == 0xe0:
        if (content[1] & 0x06) != 0:
            return "audio/mpeg", "mp3"
        return "audio/aac", "aac"
    return "application/octet-stream", "bin"


def upload_message_attachment(handler, message) -> CRMAttachment | None:
    """Compatibility name: prepares a file locally; no separate CRM HTTP call."""
    kind = ATTACHMENT_TYPES.get(message.type)
    if kind is None or not isinstance(message.media, dict) or not message.media:
        return None
    try:
        content = handler.download_media(message.media, media_type=message.type)
        if not content or len(content) > MAX_UPLOAD_BYTES:
            logger.warning("[CRM MEDIA] Attachment empty or over limit | type=%s", kind)
            return None
        scope = json.dumps([message.platform_id, message.page_id, message.sender_id, kind])
        digest = hashlib.sha256(scope.encode("utf-8"))
        digest.update(content)
        media_id = digest.hexdigest()
        mime_type, extension = _file_format(content, message.media, kind)
        attachment = CRMAttachment(
            type=kind, media_id=media_id, filename=f"{media_id}.{extension}",
            mime_type=mime_type, data=base64.b64encode(content).decode("ascii"),
        )
        logger.info("[CRM MEDIA] Prepared inline attachment | type=%s bytes=%d mime=%s", kind, len(content), mime_type)
        return attachment
    except Exception:
        logger.warning("[CRM MEDIA] Attachment preparation failed | type=%s", kind)
        return None


def get_queued_crm_attachments(entries: list[dict]) -> list[CRMAttachment]:
    attachments = []
    for entry in entries:
        if not entry.get("crm_attachment"):
            continue
        try:
            attachments.append(CRMAttachment.model_validate(entry["crm_attachment"]))
        except ValidationError:
            logger.warning("[CRM MEDIA] Invalid reference in queue")
    return attachments
