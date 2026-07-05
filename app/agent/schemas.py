from typing import Literal

from pydantic import BaseModel


Intent = Literal[
    "loan_audit",
    "bookkeeping",
    "view_ledger",
    "financial_literacy",
    "lender_verification",
    "record_commitment",
    "deactivate_commitment",
    "view_loans",
    "view_commitments",
    "unknown",
]


class AgentTextRequest(BaseModel):
    user_id: str
    language: str = "en"
    message: str


class AgentTextResponse(BaseModel):
    intent: Intent
    language: str
    suggested_skills: list[str]
    response: str
    ledger_params: dict | None = None
    loan_params: dict | None = None
    emi_payment: dict | None = None
    commitment_params: dict | None = None
    llm_fallback: bool = False



