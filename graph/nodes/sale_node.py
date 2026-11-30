import logging

from langchain_core.messages import HumanMessage, SystemMessage

from graph.prompts.sale_prompt import SALES_SYSTEM_PROMPT
from graph.state import AgentState
from llm.llm import get_gemini
from models.models import CompanyInfo, OurSolution, Reference, db
from schemas.sale import SalesResponse
from services.messaging.client_service import ClientService
from utils.history_utils import get_chat_history
from utils.llm_utils import extract_token_usage
from utils.text_utils import detect_language_fallback


logger = logging.getLogger(__name__)


def sale_node(state: AgentState) -> dict:
    """Understand customer needs and provide professional sales assistance."""

    user_message = state.get("user_message") or ""
    summary = state.get("summary") or ""
    last_bot_message = state.get("last_bot_message") or ""

    is_advertising_query = state.get(
        "is_advertising_query", False
    )

    list_all_advertised_services = state.get(
        "list_all_advertised_services", False
    )

    advertised_service_ids = []
    usage = None

    try:
        client_service = ClientService(
            platform_id=state.get("platform_id"),
            page_id=state.get("page_id"),
            sender_id=state.get("sender_id"),
        )

        history, recent_history = get_chat_history(
            state, client_service
        )

        logger.info(
            "[SALES] Processing message | history=%d",
            len(history),
        )

        # ==========================================
        # Load relevant business information
        # ==========================================

        solutions_query = OurSolution.query.order_by(
            OurSolution.id
        )

        if is_advertising_query:

            solutions = solutions_query.filter_by(
                is_advertised=True
            ).all()

            advertised_service_ids = [
                solution.id for solution in solutions
            ]

            company_description = ""
            references = []

        else:

            company = db.session.get(CompanyInfo, 1)

            company_description = (
                company.description
                if company is not None
                else ""
            )

            solutions = solutions_query.all()

            references = Reference.query.order_by(
                Reference.id
            ).all()

        logger.info(
            "[SALES] Advertising query=%s | "
            "List all=%s | Solutions=%d | References=%d",
            is_advertising_query,
            list_all_advertised_services,
            len(solutions),
            len(references),
        )

        # ==========================================
        # Prepare knowledge context
        # ==========================================

        solutions_context = "\n\n".join(
            f"Service: {solution.service_name}\n"
            f"Features: {solution.feature}"
            for solution in solutions
        )

        references_context = "\n\n".join(
            f"Project: {reference.project_name}\n"
            f"Description: {reference.description}"
            for reference in references
        )

        # ==========================================
        # Build conversation context
        # ==========================================

        context = f"""
IS_ADVERTISING_QUERY:
{str(is_advertising_query).lower()}

LIST_ALL_ADVERTISED_SERVICES:
{str(list_all_advertised_services).lower()}

COMPANY INFORMATION:
{company_description or "Not available"}

OUR SOLUTIONS:
{solutions_context or "Not available"}

PAST PROJECTS / REFERENCES:
{references_context or "Not available"}

CONVERSATION SUMMARY:
{summary or "None"}

LAST BOT MESSAGE:
{last_bot_message or "None"}

RECENT EXCHANGES:
{recent_history or "None"}

CURRENT USER MESSAGE:
{user_message}
"""

        messages = [
            SystemMessage(content=SALES_SYSTEM_PROMPT),
            HumanMessage(content=context),
        ]

        # ==========================================
        # Generate intelligent sales response
        # ==========================================

        structured_llm = get_gemini().with_structured_output(
            SalesResponse,
            include_raw=True,
        )

        result = structured_llm.invoke(messages)

        raw = result.get("raw")

        if raw is not None:
            usage = extract_token_usage(raw)

        parsed = result.get("parsed")

        if parsed is None:
            raise ValueError(
                "Gemini returned no parsed SalesResponse."
            )

        reply = parsed.reply
        summary = parsed.summary

    except Exception:

        logger.exception(
            "[SALES] Failed to generate response"
        )

        reply = detect_language_fallback(
            user_message,
            arabic=(
                "عذرًا يا فندم، حصلت مشكلة مؤقتة "
                "أثناء الرد على استفسار حضرتك. "
                "ممكن تحاول مرة تانية؟"
            ),
            default=(
                "A temporary issue occurred while processing "
                "your inquiry. Please try again."
            ),
        )

    return {
        "response": reply,
        "summary": summary,
        "last_bot_message": reply,
        "advertised_service_ids": advertised_service_ids,
        "sales_usage": usage,
    }