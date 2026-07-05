from fastapi import APIRouter

from app.agent.orchestrator import handle_text_message
from app.agent.schemas import AgentTextRequest, AgentTextResponse

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])


@router.post("/text", response_model=AgentTextResponse)
def agent_text(request: AgentTextRequest):
    return handle_text_message(request)


@router.get("/history/{user_id}")
def agent_history(user_id: str, limit: int = 15):
    from app.services.firestore_client import get_chat_history
    return {
        "status": "ok",
        "user_id": user_id,
        "history": get_chat_history(user_id, limit=limit)
    }


