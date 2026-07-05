from fastapi import APIRouter
from app.services.firestore_client import get_loans

router = APIRouter(prefix="/api/v1/loans", tags=["loans"])


@router.get("/{user_id}")
def read_loans(user_id: str):
    """
    Fetches the list of active loans recorded for the given user phone number.
    """
    loans = get_loans(user_id)
    return {
        "status": "ok",
        "user_id": user_id,
        "loans": loans
    }
