import os
import smtplib
import logging
import traceback
import threading
import time
from datetime import datetime, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Any, Dict, Optional
from dotenv import load_dotenv


load_dotenv()

logger = logging.getLogger(__name__)

SMTP_SERVER = os.environ.get("SMTP_SERVER", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
IMAP_SERVER = os.environ.get("IMAP_SERVER", "")
IMAP_PORT = int(os.environ.get("IMAP_PORT", "993"))

# Keys that may contain sensitive data and should be masked in alert emails
SENSITIVE_KEYS = {"token", "password", "secret", "key", "access_token", "api_key", "authorization"}


def _sanitize_value(key: str, val: Any) -> Any:
    if not isinstance(key, str):
        return val
    k_lower = key.lower()
    if any(s in k_lower for s in SENSITIVE_KEYS) and isinstance(val, str) and len(val) > 8:
        return val[:4] + "..." + val[-4:]
    return val


def _sanitize_context(context: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not context or not isinstance(context, dict):
        return {}
    return {k: _sanitize_value(k, v) for k, v in context.items() if v is not None}


class EmailClient:
    def __init__(self, smtp_server=None, smtp_port=None, imap_server=None, imap_port=None):
        self.smtp_server = smtp_server or os.environ.get("SMTP_SERVER", "")
        self.smtp_port = int(smtp_port or os.environ.get("SMTP_PORT", "465"))
        self.imap_server = imap_server or os.environ.get("IMAP_SERVER", "")
        self.imap_port = int(imap_port or os.environ.get("IMAP_PORT", "993"))
        
        # Deduplication / throttling state
        self._lock = threading.Lock()
        self._dedup_cache: Dict[str, Dict[str, Any]] = {}
        self._cooldown_seconds = int(os.environ.get("ALERT_COOLDOWN_SECONDS", "300"))  # 5 minutes

    def _should_throttle(self, dedup_key: str, force: bool = False) -> tuple[bool, int]:
        """Check if an alert with this key was recently sent, to prevent spam loops."""
        if force or self._cooldown_seconds <= 0:
            return False, 1

        now = time.time()
        with self._lock:
            # Clean old entries
            expired_keys = [k for k, v in self._dedup_cache.items() if now - v["first_seen"] > 3600]
            for k in expired_keys:
                del self._dedup_cache[k]

            entry = self._dedup_cache.get(dedup_key)
            if entry:
                entry["count"] += 1
                if now - entry["last_sent"] < self._cooldown_seconds:
                    return True, entry["count"]
                else:
                    entry["last_sent"] = now
                    return False, entry["count"]
            else:
                self._dedup_cache[dedup_key] = {
                    "first_seen": now,
                    "last_sent": now,
                    "count": 1,
                }
                return False, 1

    # =========================
    # SMTP Send
    # =========================
    def send_email(self, subject: str, body: str) -> bool:
        sender = os.environ.get("NOTIFICATION_EMAIL_SENDER", "")
        password = os.environ.get("NOTIFICATION_EMAIL_PASSWORD", "")
        receivers_str = os.environ.get("NOTIFICATION_EMAIL_RECEIVERS", "")
        receivers = [r.strip() for r in receivers_str.split(",") if r.strip()]

        if not self.smtp_server or not sender or not password or not receivers:
            logger.error("[NotificationCenter] SMTP alert skipped because email settings are incomplete.")
            return False

        machine_identifier = os.environ.get("SERVER_IDENTIFIER", "revy-agent")
        final_body = f"[{machine_identifier}]\n\n{body}"

        try:
            with smtplib.SMTP_SSL(self.smtp_server, self.smtp_port, timeout=15) as server:
                server.login(sender, password)
                for receiver in receivers:
                    msg = MIMEMultipart()
                    msg["From"] = sender
                    msg["To"] = receiver
                    msg["Subject"] = subject
                    msg.attach(MIMEText(final_body, "plain", "utf-8"))
                    server.send_message(msg)
            logger.info("[NotificationCenter] Alert email sent: '%s' to %s", subject, receivers)
            return True
        except Exception as e:
            logger.error("[NotificationCenter] SMTP Error sending email '%s': %s", subject, e, exc_info=True)
            return False


email_client = EmailClient()


def send_production_alert(
    subject: str,
    body_or_error: Any,
    context: Optional[Dict[str, Any]] = None,
    level: str = "ERROR",
    force: bool = False,
) -> bool:
    """
    Centralized helper function to send production alert notifications with rate-limiting.
    Included in context: page_id, client_id, booking_id, sender_id, route, etc.
    """
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    
    # Extract exception details
    error_code = "SYSTEM_ERROR"
    combined_context = {}

    if isinstance(body_or_error, Exception):
        error_type = type(body_or_error).__name__
        error_msg = str(body_or_error)
        tb_str = traceback.format_exc()
        error_str = f"Exception Type: {error_type}\nMessage: {error_msg}\nTraceback:\n{tb_str}"
    else:
        error_type = "GenericAlert"
        error_msg = str(body_or_error)
        error_str = f"Details:\n{error_msg}"

    if context and isinstance(context, dict):
        combined_context.update(context)

    sanitized_context = _sanitize_context(combined_context)

    # Throttling key
    dedup_key = f"{subject}:{error_type}:{error_code}"
    should_throttle, occurrence_count = email_client._should_throttle(dedup_key, force=force)
    
    if should_throttle:
        logger.warning(
            "[NotificationCenter] Throttled duplicate alert: '%s' | %s (Occurred %d times)",
            subject, error_type, occurrence_count
        )
        return False

    context_lines = [f"  • {k}: {v}" for k, v in sanitized_context.items()]
    context_str = "\nContext Information:\n" + "\n".join(context_lines) if context_lines else ""

    throttle_note = f"\n(Notice: this alert occurred {occurrence_count} times in the current window)" if occurrence_count > 1 else ""

    body = (
        f"🚨 PRODUCTION FAILURE / ALERT DETECTED\n"
        f"═══════════════════════════════════════════════════════════════\n"
        f"Timestamp:   {now_utc}\n"
        f"Alert Level: {level.upper()}\n"
        f"Subject:     {subject}\n"
        f"Error Code:  {error_code}\n"
        f"═══════════════════════════════════════════════════════════════\n\n"
        f"{error_str}\n"
        f"{context_str}\n"
        f"{throttle_note}"
    )

    formatted_subject = f"[{level.upper()}] {subject}"
    return email_client.send_email(subject=formatted_subject, body=body)



