from typing import Optional
from fastapi import APIRouter
from pydantic import BaseModel
from app.services.firestore_client import get_commitments, deactivate_commitment

router = APIRouter(prefix="/api/v1/commitments", tags=["commitments"])


class DeactivateRequest(BaseModel):
    user_id: str
    name: str


@router.get("/{user_id}")
def read_commitments(user_id: str):
    """
    Fetches the list of recurring commitments recorded for the given user phone number.
    """
    commitments = get_commitments(user_id)
    return {
        "status": "ok",
        "user_id": user_id,
        "commitments": commitments
    }


@router.post("/deactivate")
def deactivate_user_commitment(request: DeactivateRequest):
    """
    Deactivates an active recurring commitment by name.
    """
    success = deactivate_commitment(request.user_id, request.name)
    return {
        "status": "ok" if success else "error",
        "message": f"Commitment '{request.name}' deactivated successfully." if success else f"Commitment '{request.name}' not found or already inactive."
    }
