"""Classify customer messages for Revy's LangGraph routes."""

import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from graph.prompts.intent_prompt import INTENT_SYSTEM_PROMPT
from graph.state import AgentState
from llm.llm import get_gemini
from schemas.intent import IntentResponse, IntentType
from services.messaging.client_service import ClientService
from utils.history_utils import get_chat_history
from utils.llm_utils import extract_token_usage


logger = logging.getLogger(__name__)

def intent_node(state: AgentState) -> dict[str, Any]:
    """Return routing and advertising context as state updates."""
    user_message = state.get("user_message") or ""
    summary = state.get("summary") or ""
    last_bot_message = state.get("last_bot_message") or ""
    usage = None

    try:
        client_service = ClientService(
            platform_id=state.get("platform_id"),
            page_id=state.get("page_id"),
            sender_id=state.get("sender_id"),
        )
        _, formatted_history = get_chat_history(state, client_service)

        context = f"""Summary:
{summary}

Last Bot Message:
{last_bot_message}

Recent Exchanges:
{formatted_history or "None"}"""

        messages = [
            SystemMessage(content=INTENT_SYSTEM_PROMPT),
            HumanMessage(content=f"{context}\n\nCURRENT USER MESSAGE:\n{user_message}"),
        ]

        classifier = get_gemini().with_structured_output(
            IntentResponse,
            include_raw=True,
        )
        result = classifier.invoke(messages)

        raw = result.get("raw")
        if raw is not None:
            usage = extract_token_usage(raw)

        parsed = result.get("parsed")
        if parsed is None:
            parsing_error = result.get("parsing_error")
            raise ValueError(
                f"No valid IntentResponse (parse error: {type(parsing_error).__name__})."
            )

        is_advertising_query = parsed.intent == IntentType.SALES and parsed.is_advertising_query
        list_all_advertised_services = is_advertising_query and parsed.list_all_advertised_services
        logger.info(
            "[INTENT] Classified as %s | advertising_query=%s | list_all_advertised_services=%s",
            parsed.intent.value,
            is_advertising_query,
            list_all_advertised_services,
        )

        return {
            "intent": parsed.intent,
            "is_advertising_query": is_advertising_query,
            "list_all_advertised_services": list_all_advertised_services,
            "advertised_service_ids": [],
            "intent_usage": usage,
        }

    except Exception:
        logger.exception("[INTENT] Classification failed")
        return {
            "intent": IntentType.DIRECT,
            "is_advertising_query": False,
            "list_all_advertised_services": False,
            "advertised_service_ids": [],
            "intent_usage": usage,
        }
