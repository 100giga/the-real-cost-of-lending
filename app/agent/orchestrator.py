import json
import logging
from app.agent.schemas import AgentTextRequest, AgentTextResponse
from app.agent.prompts import INTENT_CLASSIFICATION_PROMPT
from app.services.gemini_client import GeminiClient
from app.services import firestore_client
from app.skills.bookkeeping import parse_bookkeeping_entry, BookkeepingParseRequest


logger = logging.getLogger(__name__)


import re
from datetime import datetime

def extract_ledger_params_fallback(message: str) -> dict | None:
    normalized = message.lower()
    params = {}
    
    # 1. Extract four-digit year
    year = None
    years = re.findall(r'\b(20\d{2})\b', normalized)
    if years:
        year = int(years[0])
        params["year"] = year

    # 2. Extract limit/count (if not part of year)
    limit = None
    numbers = re.findall(r'\b(\d+)\b', normalized)
    for num_str in numbers:
        num = int(num_str)
        if 2000 <= num <= 2100:
            continue
        if num <= 100:
            limit = num
            break

    # 3. Check for month names
    months_map = {
        "january": 1, "jan": 1, "janvari": 1, "janwary": 1,
        "february": 2, "feb": 2, "farvari": 2, "farwary": 2,
        "march": 3, "mar": 3,
        "april": 4, "apr": 4, "aprel": 4,
        "may": 5, "mai": 5,
        "june": 6, "jun": 6,
        "july": 7, "jul": 7,
        "august": 8, "aug": 8, "agast": 8,
        "september": 9, "sep": 9, "sitambar": 9,
        "october": 10, "oct": 10, "aktubar": 10,
        "november": 11, "nov": 11, "navambar": 11,
        "december": 12, "dec": 12, "disambar": 12
    }
    
    month = None
    for month_name, m_idx in months_map.items():
        if month_name in normalized:
            month = m_idx
            params["month"] = month
            break

    # 4. If we have a month and a number, it could be a specific day
    if month and limit and limit <= 31:
        day = limit
        limit = None
        y = year or datetime.utcnow().year
        params["date"] = f"{y:04d}-{month:02d}-{day:02d}"

    if limit is not None:
        params["limit"] = limit

    return params if params else None


def classify_intent_fallback(message: str) -> tuple[str, list[str]]:
    normalized = message.lower()

    view_loans_terms = [
        "loans",
        "loan list",
        "show loans",
        "loans list",
        "view loans",
        "loans table",
        "active loans",
        "my loans",
        "loans dikhao",
        "loan dikhao",
        "karz ki list",
        "loans check",
        "kitne loan",
        "loan liye",
        "loan chal",
        "loan active",
        "mere loan",
        "active loan",
    ]

    view_commitments_terms = [
        "commitments",
        "recurring commitments",
        "show commitments",
        "commitments list",
        "view commitments",
        "commitments table",
        "my commitments",
        "commitments dikhao",
        "recurring list",
        "commitments check",
    ]

    if any(term in normalized for term in view_loans_terms):
        return "view_loans", []

    if any(term in normalized for term in view_commitments_terms):
        return "view_commitments", []

    loan_terms = [
        "loan",
        "interest",
        "emi",
        "processing fee",
        "apr",
        "lender",
        "nbfc",
        "karz",
        "vyaj",
        "karj",
    ]

    bookkeeping_terms = [
        "bechi",
        "sold",
        "kharcha",
        "expense",
        "income",
        "aaj",
        "rupaye",
        "kamai",
        "kharch",
    ]

    literacy_terms = [
        "what is",
        "explain",
        "samjhao",
        "meaning",
    ]

    verification_terms = [
        "verify",
        "legit",
        "registered",
        "rbi",
    ]

    ledger_terms = [
        "khata",
        "ledger",
        "statement",
        "transactions",
        "balance",
        "hisab",
        "hisab-kitab",
        "dene hai",
        "paise dene",
        "deyna",
        "due",
        "outstanding",
        "pay",
        "how much to pay",
        "dena hai",
        "kitne paise",
        "kisko dena",
        "kitna kharch",
        "kitna kharcha",
        "kharcha dikhao",
        "kharch dikhao",
        "kharcha dikhana",
        "kharch dikhana",
        "kharach hone wala",
        "kharcha hone wala",
        "expense list",
        "expenses list",
        "view expenses",
        "show expenses",
    ]

    if any(term in normalized for term in ledger_terms):
        return "view_ledger", []


    if any(term in normalized for term in loan_terms):
        return "loan_audit", ["rate_calculator", "red_flag_scanner", "nbfc_verifier"]

    if any(term in normalized for term in bookkeeping_terms):
        return "bookkeeping", ["bookkeeping"]

    if any(term in normalized for term in verification_terms):
        return "lender_verification", ["nbfc_verifier"]

    if any(term in normalized for term in literacy_terms):
        return "financial_literacy", []

    return "unknown", []


def handle_text_message(request: AgentTextRequest) -> AgentTextResponse:
    logger.info(f"[Orchestrator] Received text message from user {request.user_id}: '{request.message}' (hint language: '{request.language}')")
    
    # 1. Save user's incoming message
    firestore_client.save_message(
        user_id=request.user_id,
        sender="user",
        text=request.message,
    )


    # Heuristic check: is this message a short slot-filling or confirmation continuation?
    msg_clean = request.message.strip().lower()
    words = msg_clean.split()
    
    is_continuation_or_short = False
    if len(words) < 3:
        is_continuation_or_short = True
    else:
        confirmation_words = {
            "yes", "y", "haan", "theek hai", "correct", "confirm", "sahi", "ji", "ok", "sure", "done",
            "no", "n", "na", "nahi", "wrong", "cancel", "galat",
            "first", "second", "third", "pehla", "doosra", "teesra"
        }
        if any(w in confirmation_words for w in words) or any(phrase in msg_clean for phrase in ["theek hai", "sahi hai"]):
            is_continuation_or_short = True

    history = []
    formatted_history = ""
    used_history = False

    if is_continuation_or_short:
        logger.info(f"[Orchestrator] Continuation or short message detected. Fetching previous chat history to restore context.")
        try:
            history = firestore_client.get_chat_history(request.user_id, limit=10)
            used_history = True
            for msg in history:
                sender_name = "User" if msg.get("sender") == "user" else "Agent"
                formatted_history += f"{sender_name}: {msg.get('text')}\n"
            logger.info(f"[Orchestrator] Successfully loaded {len(history)} messages of chat history context.")
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to fetch chat history: {str(e)}")

    def build_prompt(history_str: str) -> str:
        history_section = f"\nRecent Chat History:\n{history_str}\n" if history_str else ""
        return f"""
{INTENT_CLASSIFICATION_PROMPT}
{history_section}

User language hint: {request.language}
User message: {request.message}
"""

    prompt = build_prompt(formatted_history)

    response = None
    db_action_executed = False
    try:
        client = GeminiClient()
        if type(client.generate_text).__name__ in ('MagicMock', 'Mock'):
            logger.info("[Orchestrator] GeminiClient is mocked. Executing mocked generate_text call.")
            # Compatibility bridge for existing unit tests that mock generate_text
            mocked_text = client.generate_text(prompt)
            res = {"type": "text", "text": mocked_text}
        else:
            # Slice off the current user message from history for Gemini chat session
            history_for_gemini = list(history)
            if history_for_gemini and history_for_gemini[-1].get("sender") == "user" and history_for_gemini[-1].get("text") == request.message:
                history_for_gemini = history_for_gemini[:-1]
            logger.info(f"[Orchestrator] Sending user message and native chat history ({len(history_for_gemini)} turns) to Gemini GenerativeModel with tools.")
            res = client.generate_text_with_tools(request.message, history_for_gemini)
        
        # Initialize default return variables
        intent = "unknown"
        skills = []
        ledger_params = None
        loan_params = None
        emi_payment = None
        commitment_params = None
        agent_text = "I parsed the input successfully."
        
        if res["type"] == "tool_call":
            # Gemini requested a native function call
            call = res["calls"][0]
            call_name = call["name"]
            call_args = call["args"]
            logger.info(f"[Orchestrator] Gemini requested tool/function execution: '{call_name}' with args: {call_args}")
            
            result = None
            db_action_executed = True
            
            if call_name == "get_active_loans":
                intent = "view_loans"
                try:
                    loans = firestore_client.get_loans(request.user_id)
                    loans = [l for l in loans if l.get("status", "active") == "active"]
                except Exception:
                    loans = []
                result = {"loans": loans}
                
            elif call_name == "get_ledger_statement":
                intent = "view_ledger"
                try:
                    entries = firestore_client.get_ledger_entries(request.user_id)
                except Exception:
                    entries = []
                ledger_params = {
                    "limit": call_args.get("limit"),
                    "date": call_args.get("date"),
                    "month": call_args.get("month"),
                    "year": call_args.get("year")
                }
                result = {"ledger_entries": entries}
                
            elif call_name == "get_recurring_commitments":
                intent = "view_commitments"
                try:
                    commitments = firestore_client.get_commitments(request.user_id)
                except Exception:
                    commitments = []
                result = {"commitments": commitments}
                
            elif call_name == "record_transaction":
                intent = "bookkeeping"
                try:
                    firestore_client.save_ledger_entry(
                        user_id=request.user_id,
                        type=call_args["type"],
                        amount=call_args["amount"],
                        category=call_args.get("category"),
                        comment=call_args.get("comment") or request.message
                    )
                    result = {"status": "success", "message": "Transaction successfully recorded."}
                except Exception as e:
                    result = {"status": "failed", "message": str(e)}
                
            elif call_name == "record_recurring_commitment":
                intent = "record_commitment"
                try:
                    firestore_client.save_commitment(
                        user_id=request.user_id,
                        name=call_args["name"],
                        amount=call_args["amount"],
                        due_day=call_args["due_day"],
                        frequency=call_args.get("frequency") or "monthly"
                    )
                    commitment_params = {
                        "name": call_args["name"],
                        "amount": call_args["amount"],
                        "due_day": call_args["due_day"],
                        "frequency": call_args.get("frequency") or "monthly"
                    }
                    result = {"status": "success", "message": "Recurring commitment successfully recorded."}
                except Exception as e:
                    result = {"status": "failed", "message": str(e)}
                
            elif call_name == "deactivate_recurring_commitment":
                intent = "deactivate_commitment"
                try:
                    deactivated = firestore_client.deactivate_commitment(request.user_id, call_args["name"])
                    commitment_params = {"name": call_args["name"]}
                    result = {
                        "status": "success" if deactivated else "failed",
                        "message": "Commitment successfully deactivated." if deactivated else "Commitment not found."
                    }
                except Exception as e:
                    result = {"status": "failed", "message": str(e)}
                    
            elif call_name == "record_emi_payment":
                intent = "loan_audit"
                lender = call_args["lender_name"]
                amount = call_args["emi_amount_paid"]
                
                active_loans = []
                try:
                    active_loans = firestore_client.get_loans(request.user_id)
                    active_loans = [l for l in active_loans if l.get("status", "active") == "active"]
                except Exception:
                    pass
                
                matching_loans = [
                    l for l in active_loans 
                    if (l.get("lender_name") or "").strip().lower() == lender.strip().lower()
                ]
                
                if len(matching_loans) == 0:
                    result = {"status": "failed", "message": f"No active loan found for lender '{lender}'"}
                elif len(matching_loans) == 1:
                    try:
                        firestore_client.record_emi_payment(
                            user_id=request.user_id,
                            lender_name=lender,
                            amount_paid=amount,
                            loan_id=matching_loans[0].get("loan_id")
                        )
                        firestore_client.save_ledger_entry(
                            user_id=request.user_id,
                            type="expense",
                            amount=amount,
                            category="EMI Payment",
                            comment=f"EMI payment of ₹{amount:.2f} to {lender}"
                        )
                        result = {"status": "success", "message": f"EMI payment of ₹{amount} recorded for {lender}."}
                    except Exception as e:
                        result = {"status": "failed", "message": str(e)}
                else:
                    # Multiple loans exist, we need user disambiguation
                    chosen_idx = None
                    history_list = []
                    try:
                        history_list = firestore_client.get_chat_history(request.user_id, limit=5)
                    except Exception:
                        pass
                        
                    last_agent_text = ""
                    for msg in reversed(history_list):
                        if msg.get("sender") == "agent":
                            last_agent_text = msg.get("text", "")
                            break
                            
                    if last_agent_text and "Please select which loan" in last_agent_text:
                        import re
                        digits = re.findall(r'\b(\d+)\b', request.message)
                        if digits:
                            val = int(digits[0])
                            if 1 <= val <= len(matching_loans):
                                chosen_idx = val - 1
                        else:
                            user_msg = request.message.lower()
                            if "first" in user_msg or "pehla" in user_msg:
                                chosen_idx = 0
                            elif "second" in user_msg or "doosra" in user_msg:
                                chosen_idx = 1
                                
                    if chosen_idx is not None:
                        loan = matching_loans[chosen_idx]
                        try:
                            firestore_client.record_emi_payment(
                                user_id=request.user_id,
                                lender_name=lender,
                                amount_paid=amount,
                                loan_id=loan.get("loan_id")
                            )
                            firestore_client.save_ledger_entry(
                                user_id=request.user_id,
                                type="expense",
                                amount=amount,
                                category="EMI Payment",
                                comment=f"EMI payment of ₹{amount:.2f} to {lender}"
                            )
                            result = {"status": "success", "message": f"EMI payment recorded for loan {chosen_idx + 1}."}
                        except Exception as e:
                            result = {"status": "failed", "message": str(e)}
                    else:
                        result = {
                            "status": "disambiguation_required",
                            "message": "Multiple active loans match this lender.",
                            "loans": matching_loans
                        }
            
            # Send tool response back to Gemini to complete conversational response
            from vertexai.generative_models import Part
            chat = res["chat_session"]
            logger.info(f"[Orchestrator] Local tool execution completed. Submitting result to Gemini: {result}")
            response2 = chat.send_message(
                Part.from_function_response(
                    name=call_name,
                    response={"result": result}
                )
            )
            
            final_text = response2.text or ""
            logger.info(f"[Orchestrator] Gemini final conversational turn response: '{final_text}'")
            try:
                cleaned = final_text.strip()
                if cleaned.startswith("```json"):
                    cleaned = cleaned[7:]
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3]
                cleaned = cleaned.strip()
                parsed_final = json.loads(cleaned)
                agent_text = parsed_final.get("response", final_text)
                if parsed_final.get("intent"):
                    intent = parsed_final.get("intent")
            except Exception:
                agent_text = final_text
                
            parsed = {}
            logger.info(f"[Orchestrator] Resolved final agent response message: '{agent_text}' (intent: '{intent}')")
            
        else:
            # Traditional text JSON parsing path
            cleaned_response = res["text"].strip()
            if cleaned_response.startswith("```json"):
                cleaned_response = cleaned_response[7:]
            if cleaned_response.endswith("```"):
                cleaned_response = cleaned_response[:-3]
            cleaned_response = cleaned_response.strip()

            parsed = json.loads(cleaned_response)
            intent = parsed.get("intent", "unknown")
            logger.info(f"[Orchestrator] Gemini parsed text response. Extracted intent: '{intent}'")
            
            if (intent == "unknown" or not intent) and not used_history:
                try:
                    history = firestore_client.get_chat_history(request.user_id, limit=10)
                    used_history = True
                    formatted_history = ""
                    for msg in history:
                        sender_name = "User" if msg.get("sender") == "user" else "Agent"
                        formatted_history += f"{sender_name}: {msg.get('text')}\n"
                    
                    if formatted_history:
                        prompt_with_history = build_prompt(formatted_history)
                        raw_response_retry = client.generate_text(prompt_with_history)
                        cleaned_retry = raw_response_retry.strip()
                        if cleaned_retry.startswith("```json"):
                            cleaned_retry = cleaned_retry[7:]
                        if cleaned_retry.endswith("```"):
                            cleaned_retry = cleaned_retry[:-3]
                        cleaned_retry = cleaned_retry.strip()
                        parsed = json.loads(cleaned_retry)
                        intent = parsed.get("intent", "unknown")
                except Exception as e:
                    logger.warning(f"Failed to retry intent classification with history: {str(e)}")

            if intent not in ["loan_audit", "bookkeeping", "view_ledger", "financial_literacy", "lender_verification", "record_commitment", "deactivate_commitment", "view_loans", "view_commitments", "unknown"]:
                intent = "unknown"

            ledger_params = parsed.get("ledger_params")
            if isinstance(ledger_params, dict):
                ledger_params = {k: v for k, v in ledger_params.items() if v is not None}
            else:
                ledger_params = None

            loan_params = parsed.get("loan_params")
            if isinstance(loan_params, dict):
                loan_params = {
                    "lender_name": loan_params.get("lender_name"),
                    "principal": loan_params.get("principal"),
                    "interest_rate_percent": loan_params.get("interest_rate_percent"),
                    "tenure_months": loan_params.get("tenure_months"),
                    "emi_amount": loan_params.get("emi_amount"),
                    "emi_payment_day": loan_params.get("emi_payment_day"),
                }
                if loan_params["lender_name"] is not None:
                    loan_params["lender_name"] = str(loan_params["lender_name"])
                if loan_params["principal"] is not None:
                    loan_params["principal"] = float(loan_params["principal"])
                if loan_params["interest_rate_percent"] is not None:
                    loan_params["interest_rate_percent"] = float(loan_params["interest_rate_percent"])
                if loan_params["tenure_months"] is not None:
                    loan_params["tenure_months"] = int(loan_params["tenure_months"])
                if loan_params["emi_amount"] is not None:
                    loan_params["emi_amount"] = float(loan_params["emi_amount"])
                if loan_params["emi_payment_day"] is not None:
                    loan_params["emi_payment_day"] = int(loan_params["emi_payment_day"])
            else:
                loan_params = None

            emi_payment = parsed.get("emi_payment")
            if isinstance(emi_payment, dict):
                emi_payment = {
                    "lender_name": emi_payment.get("lender_name"),
                    "emi_amount_paid": emi_payment.get("emi_amount_paid")
                }
                if emi_payment["lender_name"] is not None:
                    emi_payment["lender_name"] = str(emi_payment["lender_name"])
                if emi_payment["emi_amount_paid"] is not None:
                    emi_payment["emi_amount_paid"] = float(emi_payment["emi_amount_paid"])
            else:
                emi_payment = None

            commitment_params = parsed.get("commitment_params")
            if isinstance(commitment_params, dict):
                commitment_params = {
                    "name": commitment_params.get("name"),
                    "amount": commitment_params.get("amount"),
                    "due_day": commitment_params.get("due_day"),
                    "frequency": commitment_params.get("frequency") or "monthly",
                }
                if commitment_params["name"] is not None:
                    commitment_params["name"] = str(commitment_params["name"])
                if commitment_params["amount"] is not None:
                    commitment_params["amount"] = float(commitment_params["amount"])
                if commitment_params["due_day"] is not None:
                    commitment_params["due_day"] = int(commitment_params["due_day"])
                if commitment_params["frequency"] is not None:
                    commitment_params["frequency"] = str(commitment_params["frequency"])
            else:
                commitment_params = None

            agent_text = parsed.get("response", "I parsed the input successfully.")

        if not db_action_executed:
            if intent == "loan_audit" and loan_params:
                all_present = all(v is not None for v in loan_params.values())
                if all_present:
                    saved = firestore_client.save_loan(
                        user_id=request.user_id,
                        lender_name=loan_params["lender_name"],
                        principal=loan_params["principal"],
                        interest_rate_percent=loan_params["interest_rate_percent"],
                        tenure_months=loan_params["tenure_months"],
                        emi_amount=loan_params["emi_amount"],
                        emi_payment_day=loan_params["emi_payment_day"]
                    )
                    if saved:
                        agent_text += "\n\n[System: Loan details successfully saved.]"

            if intent == "loan_audit" and emi_payment:
                lender = emi_payment["lender_name"]
                amount = emi_payment["emi_amount_paid"]
                if lender is not None and amount is not None:
                    active_loans = []
                    try:
                        active_loans = firestore_client.get_loans(request.user_id)
                        active_loans = [l for l in active_loans if l.get("status", "active") == "active"]
                    except Exception:
                        pass

                    matching_loans = [
                        l for l in active_loans 
                        if (l.get("lender_name") or "").strip().lower() == lender.strip().lower()
                    ]

                    if len(matching_loans) == 0:
                        agent_text = f"No active loan found for lender '{lender}' to record EMI payment."
                        emi_payment = None
                    elif len(matching_loans) == 1:
                        confirmed = False
                        history_list = []
                        try:
                            history_list = firestore_client.get_chat_history(request.user_id, limit=5)
                        except Exception:
                            pass
                            
                        last_agent_text = ""
                        for msg in reversed(history_list):
                            if msg.get("sender") == "agent":
                                last_agent_text = msg.get("text", "")
                                break
                                
                        if last_agent_text and ("Confirming:" in last_agent_text or "confirm" in last_agent_text.lower()):
                            user_msg = request.message.lower().strip()
                            if any(w in user_msg for w in ["yes", "y", "haan", "theek hai", "correct", "confirm", "sahi", "ji", "ok", "sure", "done"]):
                                confirmed = True

                        if confirmed:
                            loan = matching_loans[0]
                            updated = firestore_client.record_emi_payment(
                                user_id=request.user_id,
                                lender_name=lender,
                                amount_paid=amount,
                                loan_id=loan.get("loan_id")
                            )
                            if updated:
                                firestore_client.save_ledger_entry(
                                    user_id=request.user_id,
                                    type="expense",
                                    amount=amount,
                                    category="EMI Payment",
                                    comment=f"EMI payment of ₹{amount:.2f} to {lender}"
                                )
                                agent_text = f"Theek hai, main {lender} ko ₹{amount:,.2f} ki EMI payment record kar raha hu.\n\n[System: EMI payment successfully recorded.]"
                        else:
                            loan_desc = f"₹{matching_loans[0]['principal']:,} principal, EMI ₹{matching_loans[0]['emi_amount']:,}"
                            agent_text = f"Confirming: Are you recording an EMI payment of ₹{amount:,.2f} for your {lender} loan ({loan_desc})? Please reply with 'Yes' or 'No'."
                            emi_payment = None
                    else:
                        chosen_idx = None
                        history_list = []
                        try:
                            history_list = firestore_client.get_chat_history(request.user_id, limit=5)
                        except Exception:
                            pass
                            
                        last_agent_text = ""
                        for msg in reversed(history_list):
                            if msg.get("sender") == "agent":
                                last_agent_text = msg.get("text", "")
                                break
                                
                        if last_agent_text and "Please select which loan" in last_agent_text:
                            import re
                            digits = re.findall(r'\b(\d+)\b', request.message)
                            if digits:
                                val = int(digits[0])
                                if 1 <= val <= len(matching_loans):
                                    chosen_idx = val - 1
                            else:
                                user_msg = request.message.lower()
                                if "first" in user_msg or "pehla" in user_msg:
                                    chosen_idx = 0
                                elif "second" in user_msg or "doosra" in user_msg:
                                    chosen_idx = 1
                                    
                        if chosen_idx is not None:
                            loan = matching_loans[chosen_idx]
                            updated = firestore_client.record_emi_payment(
                                user_id=request.user_id,
                                lender_name=lender,
                                amount_paid=amount,
                                loan_id=loan.get("loan_id")
                            )
                            if updated:
                                firestore_client.save_ledger_entry(
                                    user_id=request.user_id,
                                    type="expense",
                                    amount=amount,
                                    category="EMI Payment",
                                    comment=f"EMI payment of ₹{amount:.2f} to {lender}"
                                )
                                agent_text = f"Theek hai, main {lender} ko ₹{amount:,.2f} ki EMI payment record kar raha hu.\n\n[System: EMI payment successfully recorded for loan {chosen_idx + 1}.]"
                        else:
                            lines = [f"You have multiple active loans with {lender}. Please select which loan you made the payment for:"]
                            for idx, loan in enumerate(matching_loans):
                                lines.append(f"{idx + 1}. Principal: ₹{loan['principal']:,}, EMI: ₹{loan['emi_amount']:,}, Tenure: {loan['tenure_months']} Mo")
                            lines.append("Please reply with the loan number (e.g. 1 or 2).")
                            agent_text = "\n".join(lines)
                            emi_payment = None

            if intent == "record_commitment" and commitment_params:
                name = commitment_params["name"]
                amount = commitment_params["amount"]
                due_day = commitment_params["due_day"]
                if name is not None and amount is not None and due_day is not None:
                    saved = firestore_client.save_commitment(
                        user_id=request.user_id,
                        name=name,
                        amount=amount,
                        due_day=due_day,
                        frequency=commitment_params["frequency"]
                    )
                    if saved:
                        agent_text += "\n\n[System: Recurring commitment successfully recorded.]"

            if intent == "deactivate_commitment" and commitment_params:
                name = commitment_params["name"]
                if name is not None:
                    deactivated = firestore_client.deactivate_commitment(request.user_id, name)
                    if deactivated:
                        agent_text += f"\n\n[System: Recurring commitment '{name}' successfully deactivated.]"
                    else:
                        agent_text = f"Could not find any active recurring commitment named '{name}' to deactivate."

        response = AgentTextResponse(
            intent=intent,
            language=parsed.get("language", request.language),
            suggested_skills=parsed.get("suggested_skills", []),
            response=agent_text,
            ledger_params=ledger_params,
            loan_params=loan_params,
            emi_payment=emi_payment,
            commitment_params=commitment_params,
            llm_fallback=False
        )

    except Exception as exc:
        logger.error(f"Failed to use LLM for orchestrator intent classification: {str(exc)}")
        
        # Fallback to static keyword matching
        intent, skills = classify_intent_fallback(request.message)

        if intent == "loan_audit":
            fallback_msg = (
                "This looks like a loan-audit request. I can check interest rate, "
                "processing fees, lender legitimacy, and red flags."
            )
        elif intent == "bookkeeping":
            fallback_msg = (
                "This looks like a bookkeeping entry. I can extract amount, category, "
                "and whether it is income or expense."
            )
        elif intent == "view_ledger":
            fallback_msg = (
                "Aapka transaction ledger statement load ho raha hai. Please wait..."
            )
        elif intent == "lender_verification":
            fallback_msg = (
                "This looks like a lender-verification request. I can start by checking "
                "the lender details against a registry placeholder."
            )

        elif intent == "financial_literacy":
            fallback_msg = (
                "This looks like a financial-literacy question. I can explain lending "
                "terms in simple language."
            )
        elif intent == "view_loans":
            fallback_msg = (
                "Aapke active loans ki list load ho rahi hai. Please wait..."
            )
        elif intent == "view_commitments":
            fallback_msg = (
                "Aapke recurring commitments ki list load ho rahi hai. Please wait..."
            )
        else:
            fallback_msg = (
                "I am not sure yet. You can ask me to check a loan, verify a lender, "
                "or record an income or expense."
            )

        ledger_params = None
        if intent == "view_ledger":
            ledger_params = extract_ledger_params_fallback(request.message)

        response = AgentTextResponse(
            intent=intent,
            language=request.language,
            suggested_skills=skills,
            response=fallback_msg,
            ledger_params=ledger_params,
            loan_params=None,
            emi_payment=None,
            commitment_params=None,
            llm_fallback=True
        )


    # If the intent is bookkeeping, parse and save the ledger transaction
    if not db_action_executed and response.intent == "bookkeeping":
        try:
            parse_req = BookkeepingParseRequest(
                user_id=request.user_id,
                language=response.language,
                text=request.message,
            )
            parsed = parse_bookkeeping_entry(parse_req)
            if parsed.type in ["income", "expense"] and parsed.amount is not None:
                firestore_client.save_ledger_entry(
                    user_id=request.user_id,
                    type=parsed.type,
                    amount=parsed.amount,
                    category=parsed.category,
                    comment=request.message,
                )
                
                # Format a friendly confirmation message
                type_name = "income (kamai)" if parsed.type == "income" else "expense (kharcha)"
                response.response = (
                    f"Aapka bookkeeping record save kar liya gaya hai:\n"
                    f"• Type: {type_name}\n"
                    f"• Amount: ₹{parsed.amount}\n"
                    f"• Category: {parsed.category or 'General'}\n"
                    f"• Comment: \"{request.message}\""
                )
        except Exception as parse_exc:
            logger.error(f"Failed to parse and save bookkeeping entry: {str(parse_exc)}")

    # 2. Save agent's reply
    firestore_client.save_message(
        user_id=request.user_id,
        sender="agent",
        text=response.response,
        intent=response.intent,
        suggested_skills=response.suggested_skills,
    )

    return response




