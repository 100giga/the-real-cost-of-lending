from typing import Optional, Any, Dict, List

import vertexai
from vertexai.generative_models import GenerativeModel

from app.core.config import settings


class GeminiClient:
    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
    ):
        self.project_id = project_id or settings.gcp_project_id
        self.location = location or settings.google_cloud_location
        self.model_name = model_name or settings.gemini_model

    def generate_text(self, prompt: str) -> str:
        import os
        if os.getenv("MOCK_GEMINI") == "true":
            raise Exception("MOCK_GEMINI is enabled. Falling back to static classification.")

        vertexai.init(
            project=self.project_id,
            location=self.location,
        )

        model = GenerativeModel(self.model_name)
        response = model.generate_content(prompt)

        return response.text or ""

    def generate_text_with_tools(self, message: str, history: List[Dict[str, Any]]) -> Dict[str, Any]:
        import os
        import sys
        if os.getenv("MOCK_GEMINI") == "true":
            raise Exception("MOCK_GEMINI is enabled. Falling back to static classification.")

        vertexai.init(
            project=self.project_id,
            location=self.location,
        )

        # Import standard generative model types
        from vertexai.generative_models import FunctionDeclaration, Tool, GenerativeModel, Content, Part

        # 1. Define active loans lookup tool
        get_active_loans_declaration = FunctionDeclaration(
            name="get_active_loans",
            description="Retrieve the active loans list for the current user.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "user_id": {"type": "STRING", "description": "The user's phone number or ID."}
                },
                "required": ["user_id"]
            }
        )

        # 2. Define ledger transactions statement lookup tool
        get_ledger_statement_declaration = FunctionDeclaration(
            name="get_ledger_statement",
            description="Retrieve the transaction statement and outstanding dues summary for the user.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "user_id": {"type": "STRING", "description": "The user's phone number or ID."},
                    "limit": {"type": "INTEGER", "description": "Limit the number of transactions returned."},
                    "month": {"type": "INTEGER", "description": "Filter transactions by month (1-12)."},
                    "year": {"type": "INTEGER", "description": "Filter transactions by a four-digit year."}
                },
                "required": ["user_id"]
            }
        )

        # 3. Define recurring commitments statement lookup tool
        get_recurring_commitments_declaration = FunctionDeclaration(
            name="get_recurring_commitments",
            description="Retrieve the active recurring commitments (monthly bills/obligations) for the user.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "user_id": {"type": "STRING", "description": "The user's phone number or ID."}
                },
                "required": ["user_id"]
            }
        )

        # 4. Define bookkeeping record transaction tool
        record_transaction_declaration = FunctionDeclaration(
            name="record_transaction",
            description="Record/log a new income or expense transaction in the ledger (bookkeeping).",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "user_id": {"type": "STRING", "description": "The user's phone number or ID."},
                    "type": {"type": "STRING", "enum": ["income", "expense"], "description": "The type of transaction (income or expense)."},
                    "amount": {"type": "NUMBER", "description": "The numeric amount of the transaction."},
                    "category": {"type": "STRING", "description": "Optional category of the transaction (e.g. raw material, rent, salary, sales)."},
                    "comment": {"type": "STRING", "description": "Optional description or original entry comment."}
                },
                "required": ["user_id", "type", "amount"]
            }
        )

        # 5. Define recording a new commitment tool
        record_recurring_commitment_declaration = FunctionDeclaration(
            name="record_recurring_commitment",
            description="Record a new recurring monthly commitment/bill specifying name, amount, and due day of the month.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "user_id": {"type": "STRING", "description": "The user's phone number or ID."},
                    "name": {"type": "STRING", "description": "The description/name of the commitment (e.g. equipment rent)."},
                    "amount": {"type": "NUMBER", "description": "The recurring billing amount."},
                    "due_day": {"type": "INTEGER", "description": "The day of the month when the commitment is due (1-31)."},
                    "frequency": {"type": "STRING", "description": "Default 'monthly'."}
                },
                "required": ["user_id", "name", "amount", "due_day"]
            }
        )

        # 6. Define deactivating a commitment tool
        deactivate_recurring_commitment_declaration = FunctionDeclaration(
            name="deactivate_recurring_commitment",
            description="Cancel, delete, or deactivate a recurring commitment.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "user_id": {"type": "STRING", "description": "The user's phone number or ID."},
                    "name": {"type": "STRING", "description": "The name of the commitment to cancel."}
                },
                "required": ["user_id", "name"]
            }
        )

        # 7. Define recording an EMI payment tool
        record_emi_payment_declaration = FunctionDeclaration(
            name="record_emi_payment",
            description="Record/log an EMI payment made to a specific lender.",
            parameters={
                "type": "OBJECT",
                "properties": {
                    "user_id": {"type": "STRING", "description": "The user's phone number or ID."},
                    "lender_name": {"type": "STRING", "description": "The name of the lender/bank paid."},
                    "emi_amount_paid": {"type": "NUMBER", "description": "The amount paid for the EMI."}
                },
                "required": ["user_id", "lender_name", "emi_amount_paid"]
            }
        )

        # Bundle declarations
        db_tools = Tool(
            function_declarations=[
                get_active_loans_declaration,
                get_ledger_statement_declaration,
                get_recurring_commitments_declaration,
                record_transaction_declaration,
                record_recurring_commitment_declaration,
                deactivate_recurring_commitment_declaration,
                record_emi_payment_declaration
            ]
        )

        from app.agent.prompts import INTENT_CLASSIFICATION_PROMPT

        model = GenerativeModel(
            self.model_name,
            tools=[db_tools],
            system_instruction=INTENT_CLASSIFICATION_PROMPT
        )

        formatted_history = []
        for msg in history:
            role = "user" if msg.get("sender") == "user" else "model"
            formatted_history.append(
                Content(role=role, parts=[Part.from_text(msg.get("text", ""))])
            )

        chat = model.start_chat(history=formatted_history)
        
        # Turn 1: Send user message to LLM
        response = chat.send_message(message)
        
        # Check if model wants to call a tool
        if response.candidates and response.candidates[0].function_calls:
            function_calls = response.candidates[0].function_calls
            return {
                "type": "tool_call",
                "calls": [
                    {
                        "name": call.name,
                        "args": dict(call.args)
                    } for call in function_calls
                ],
                "chat_session": chat
            }
        
        return {
            "type": "text",
            "text": response.text or ""
        }
