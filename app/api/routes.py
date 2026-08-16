"""FastAPI routes for the RAG chatbot API."""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from app.api.rate_limit import limiter
from app.config import settings
from app.models.chat import ChatRequest, ChatResponse, SourceDoc
from app.services.rag_service import answer_question

logger = logging.getLogger(__name__)

router = APIRouter()


def verify_api_key(x_api_key: str = Header(default=None)) -> bool:
    """Verify the API key header against the configured RAG_API_KEY."""
    api_key = settings.rag_api_key
    if not api_key:
        return True
    if x_api_key == api_key:
        return True
    raise HTTPException(status_code=401, detail="Unauthorized")


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Chat with the RAG-powered assistant",
    dependencies=[Depends(verify_api_key)],
    tags=["chat"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def chat(request: Request, body: ChatRequest) -> ChatResponse:
    """Handle a user query and return the generated answer with source documents.

    The service retrieves relevant context from the ChromaDB vector store,
    injects it into the prompt, and generates a response via the local LLM.
    """
    try:
        result: dict[str, Any] = answer_question(body.message)
        sources: list[SourceDoc] = [
            SourceDoc(
                content=src["content"],
                source=src["source"],
                score=src["score"],
            )
            for src in result.get("sources", [])
        ]
        return ChatResponse(
            answer=str(result["answer"]),
            sources=sources,
        )
    except Exception:
        logger.error("Error processing query", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred.")
