"""
Solara Phase 2 — API Entry Point
==================================

Clean API that delegates everything to rag_chain.answer().
Safety, routing, retrieval, and generation all happen inside rag_chain.

Endpoints:
  GET  /ai/status  — health check + LLM config
  POST /ai/answer  — main chat endpoint
"""

import os
import logging
from typing import Dict, Any, Optional
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from api.schemas import AnswerRequest, AnswerResponse, Safety
from src.solara_ds import rag_chain
from src.solara_ds.facade_llm import _pick_route
from src.solara_ds.redaction import redact_text

# Import routers
from api.routes_flags import router as flags_router
from api.routes_sessions import router as sessions_router
from api.routes_users import router as users_router
from api.routes_tenants import router as tenants_router
from api.routes_doctors import router as doctors_router

app = FastAPI(title="Solara AI API", version="2.0.0")
logger = logging.getLogger(__name__)


# Global exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "detail": str(exc)},
    )


# Include routers
app.include_router(flags_router, prefix="/ai", tags=["flags"])
app.include_router(sessions_router, prefix="/ai", tags=["sessions"])
app.include_router(users_router, prefix="/ai/users", tags=["users"])
app.include_router(tenants_router, prefix="/ai/tenants", tags=["tenants"])
app.include_router(doctors_router, prefix="/ai/doctors", tags=["doctors"])


@app.get("/ai/status")
@app.get("/status")
def status():
    """Health check + LLM config."""
    route = _pick_route() or {}
    return {
        "ok": True,
        "module": "ai",
        "status": "ready",
        "version": "2.0.0",
        "env": os.getenv("ENV", "dev"),
        "llm_provider": route.get("provider"),
        "llm_model": route.get("model"),
        "route": route.get("route"),
        "session_support": True,
    }


@app.post("/ai/answer", response_model=AnswerResponse)
def answer_api(req: AnswerRequest) -> AnswerResponse:
    """
    Main chat endpoint.

    Delegates all logic to rag_chain.answer():
      - PII redaction
      - KNN safety classification
      - Smalltalk/capabilities routing
      - Retrieval (hybrid search)
      - LLM generation
      - Citation formatting
    """
    # Build context
    hospital_id = req.hospital_id or req.tenant_id
    conv_id = req.conversation_id or req.session_id

    context: Dict[str, Any] = {
        "hospital_id": hospital_id,
        "k": req.k,
        "user_id": req.user_id,
        "conversation_id": conv_id,
        "session_id": conv_id,
    }

    if getattr(req, "history", None):
        context["history"] = req.history

    # Call rag_chain — it handles everything
    try:
        payload = rag_chain.answer(req.query, context)
    except Exception as e:
        logger.error(f"RAG chain error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to generate answer: {str(e)}")

    # Ensure safety dict is a Safety object
    safety_dict = payload.get("safety", {})
    try:
        safety = Safety(**safety_dict)
    except Exception:
        safety = Safety(
            action="allow", klass="allow", reasons=["clean"],
            severity="low", confidence=0.5,
        )

    payload["safety"] = safety

    # Mirror conv_id
    if conv_id:
        payload["conversation_id"] = conv_id
        payload["session_id"] = conv_id

    try:
        return AnswerResponse(**payload)
    except Exception as e:
        logger.error(f"Response serialization error: {e}", exc_info=True)
        return AnswerResponse(
            answer="I encountered an error. Please try again.",
            citations=[], citation_urls=[], disclaimer="",
            safety=safety, prompt_id="error",
        )
