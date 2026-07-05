import json
import logging
import os
from datetime import datetime
from typing import Any
from google.cloud import firestore

from app.core.config import settings

logger = logging.getLogger(__name__)

LOCAL_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "local_chat_history.json",
)

LOCAL_LEDGER_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "local_ledger.json",
)

LOCAL_LOANS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "local_loans.json",
)

LOCAL_COMMITMENTS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "local_commitments.json",
)




# Global status tracking for Firestore connectivity
_firestore_disabled = False


def get_firestore_client() -> firestore.Client | None:
    global _firestore_disabled
    if _firestore_disabled or settings.use_local_db:
        return None
    try:
        # Initialises the Firestore client using default GCP credentials
        return firestore.Client()
    except Exception as exc:
        logger.warning(f"Firestore Client initialisation failed: {str(exc)}")
        _firestore_disabled = True
        return None


def get_firestore_status() -> dict[str, str]:
    if settings.use_local_db:
        return {
            "status": "local",
            "message": "Configured to use local database files.",
        }
    client = get_firestore_client()
    if client is not None:
        return {
            "status": "ok",
            "message": "Firestore client initialised successfully.",
        }
    return {
        "status": "fallback",
        "message": f"Firestore client offline. Using local file fallback at {LOCAL_DB_PATH}.",
    }


def _save_message_local(
    user_id: str,
    sender: str,
    text: str,
    intent: str | None = None,
    suggested_skills: list[str] | None = None,
) -> bool:
    try:
        os.makedirs(os.path.dirname(LOCAL_DB_PATH), exist_ok=True)
        
        # Load existing db
        db = {}
        if os.path.exists(LOCAL_DB_PATH):
            try:
                with open(LOCAL_DB_PATH, "r", encoding="utf-8") as f:
                    db = json.load(f)
            except Exception:
                db = {}

        # Add message payload
        msg_payload = {
            "sender": sender,
            "text": text,
            "timestamp": datetime.utcnow().isoformat(),
        }
        if intent is not None:
            msg_payload["intent"] = intent
        if suggested_skills is not None:
            msg_payload["suggested_skills"] = suggested_skills

        # Append to user's history list
        if user_id not in db:
            db[user_id] = []
        db[user_id].append(msg_payload)

        # Save back
        with open(LOCAL_DB_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        return True
    except Exception as exc:
        logger.error(f"Failed to save message to local JSON database: {str(exc)}")
        return False


def _get_chat_history_local(user_id: str, limit: int = 15) -> list[dict[str, Any]]:
    try:
        if not os.path.exists(LOCAL_DB_PATH):
            return []
        with open(LOCAL_DB_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
        history = db.get(user_id, [])
        return history[-limit:]
    except Exception as exc:
        logger.error(f"Failed to load chat history from local JSON database: {str(exc)}")
        return []


def _save_ledger_entry_local(
    user_id: str,
    type: str,
    amount: float,
    category: str | None,
    comment: str,
) -> bool:
    try:
        os.makedirs(os.path.dirname(LOCAL_LEDGER_PATH), exist_ok=True)
        db = {}
        if os.path.exists(LOCAL_LEDGER_PATH):
            try:
                with open(LOCAL_LEDGER_PATH, "r", encoding="utf-8") as f:
                    db = json.load(f)
            except Exception:
                db = {}

        payload = {
            "type": type,
            "amount": amount,
            "category": category,
            "comment": comment,
            "timestamp": datetime.utcnow().isoformat(),
        }

        if user_id not in db:
            db[user_id] = []
        db[user_id].append(payload)

        with open(LOCAL_LEDGER_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        return True
    except Exception as exc:
        logger.error(f"Failed to save local ledger entry: {str(exc)}")
        return False


def _get_ledger_entries_local(user_id: str, limit: int = 30) -> list[dict[str, Any]]:
    try:
        if not os.path.exists(LOCAL_LEDGER_PATH):
            return []
        with open(LOCAL_LEDGER_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
        entries = db.get(user_id, [])
        return entries[-limit:]
    except Exception as exc:
        logger.error(f"Failed to load local ledger entries: {str(exc)}")
        return []



def save_message(
    user_id: str,
    sender: str,
    text: str,
    intent: str | None = None,
    suggested_skills: list[str] | None = None,
) -> bool:
    """
    Persists a message locally (for POC/session-fallback).
    Bypasses Cloud Firestore database to avoid storing persistent chat logs in production.
    """
    return _save_message_local(user_id, sender, text, intent, suggested_skills)


def get_chat_history(user_id: str, limit: int = 15) -> list[dict[str, Any]]:
    """
    Retrieves the chat history for a user locally (for POC/session-fallback).
    Bypasses Cloud Firestore database.
    """
    return _get_chat_history_local(user_id, limit)


def save_ledger_entry(
    user_id: str,
    type: str,
    amount: float,
    category: str | None,
    comment: str,
) -> bool:
    """
    Persists a bookkeeping transaction under users/{user_id}/ledger in Firestore.
    Falls back to a local JSON file if Firestore client is disabled or fails.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _save_ledger_entry_local(user_id, type, amount, category, comment)

    try:
        user_ref = client.collection("users").document(user_id)
        # Update user profile metadata
        user_ref.set(
            {
                "phone_number": user_id,
                "last_active": firestore.SERVER_TIMESTAMP,
            },
            merge=True,
        )

        # Add to subcollection
        ledger_ref = user_ref.collection("ledger").document()
        payload = {
            "type": type,
            "amount": amount,
            "currency": "INR",
            "category": category,
            "comment": comment,
            "timestamp": firestore.SERVER_TIMESTAMP,
        }
        ledger_ref.set(payload)
        return True
    except Exception as exc:
        logger.warning(
            f"Firestore save_ledger_entry failed: {str(exc)}. Switching to local file fallback."
        )
        _firestore_disabled = True
        return _save_ledger_entry_local(user_id, type, amount, category, comment)


def get_ledger_entries(user_id: str, limit: int = 30) -> list[dict[str, Any]]:
    """
    Retrieves the ledger transactions for a user, sorted chronologically.
    Falls back to a local JSON file if Firestore client is disabled or fails.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _get_ledger_entries_local(user_id, limit)

    try:
        user_ref = client.collection("users").document(user_id)
        ledger_ref = user_ref.collection("ledger")
        
        query = ledger_ref.order_by("timestamp", direction=firestore.Query.DESCENDING).limit(limit)
        docs = query.stream()

        entries = []
        for doc in docs:
            data = doc.to_dict()
            ts = data.get("timestamp")
            if ts:
                try:
                    data["timestamp"] = ts.isoformat()
                except AttributeError:
                    data["timestamp"] = str(ts)
            else:
                data["timestamp"] = ""
            entries.append(data)

        entries.reverse()
        return entries
    except Exception as exc:
        logger.warning(
            f"Firestore get_ledger_entries failed: {str(exc)}. Switching to local file fallback."
        )
        _firestore_disabled = True
        return _get_ledger_entries_local(user_id, limit)


def deduplicate_loans_list(loans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique_loans = []
    seen = set()
    for loan in loans:
        # Provide defaults for backward compatibility and tracking initialization
        if "emis_paid" not in loan:
            loan["emis_paid"] = 0
        if "total_amount_paid" not in loan:
            loan["total_amount_paid"] = 0.0
        if "amount_remaining" not in loan:
            loan["amount_remaining"] = float(loan.get("emi_amount") or 0.0) * int(loan.get("tenure_months") or 0)
        if "status" not in loan:
            loan["status"] = "active"

        lender = (loan.get("lender_name") or "").strip().lower()
        principal = float(loan.get("principal") or 0.0)
        rate = float(loan.get("interest_rate_percent") or 0.0)
        tenure = int(loan.get("tenure_months") or 0)
        emi = float(loan.get("emi_amount") or 0.0)
        due = int(loan.get("emi_payment_day") or 0)
        
        key = (
            lender,
            round(principal, 2),
            round(rate, 2),
            tenure,
            round(emi, 2),
            due
        )
        if key not in seen:
            seen.add(key)
            unique_loans.append(loan)
    return unique_loans


def _save_loan_local(
    user_id: str,
    lender_name: str,
    principal: float,
    interest_rate_percent: float,
    tenure_months: int,
    emi_amount: float,
    emi_payment_day: int,
) -> bool:
    try:
        os.makedirs(os.path.dirname(LOCAL_LOANS_PATH), exist_ok=True)
        db = {}
        if os.path.exists(LOCAL_LOANS_PATH):
            try:
                with open(LOCAL_LOANS_PATH, "r", encoding="utf-8") as f:
                    db = json.load(f)
            except Exception:
                db = {}
                
        # Check if identical loan already exists
        existing = db.get(user_id, [])
        for loan in existing:
            l_name = (loan.get("lender_name") or "").strip().lower()
            if (
                l_name == lender_name.strip().lower()
                and abs(float(loan.get("principal") or 0.0) - principal) < 0.01
                and abs(float(loan.get("interest_rate_percent") or 0.0) - interest_rate_percent) < 0.01
                and int(loan.get("tenure_months") or 0) == tenure_months
                and abs(float(loan.get("emi_amount") or 0.0) - emi_amount) < 0.01
                and int(loan.get("emi_payment_day") or 0) == emi_payment_day
            ):
                logger.info("Local loan duplicate detected. Skipping save.")
                return True

        import uuid
        payload = {
            "loan_id": str(uuid.uuid4()),
            "lender_name": lender_name,
            "principal": principal,
            "interest_rate_percent": interest_rate_percent,
            "tenure_months": tenure_months,
            "emi_amount": emi_amount,
            "emi_payment_day": emi_payment_day,
            "emis_paid": 0,
            "total_amount_paid": 0.0,
            "amount_remaining": emi_amount * tenure_months,
            "status": "active",
            "timestamp": datetime.utcnow().isoformat(),
        }
        
        if user_id not in db:
            db[user_id] = []
        db[user_id].append(payload)
        
        with open(LOCAL_LOANS_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        return True
    except Exception as exc:
        logger.error(f"Failed to save local loan: {str(exc)}")
        return False


def _get_loans_local(user_id: str) -> list[dict[str, Any]]:
    try:
        if not os.path.exists(LOCAL_LOANS_PATH):
            return []
        with open(LOCAL_LOANS_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
        loans = db.get(user_id, [])
        return deduplicate_loans_list(loans)
    except Exception as exc:
        logger.error(f"Failed to load local loans: {str(exc)}")
        return []


def _record_emi_payment_local(user_id: str, lender_name: str, amount_paid: float, loan_id: str | None = None) -> bool:
    try:
        os.makedirs(os.path.dirname(LOCAL_LOANS_PATH), exist_ok=True)
        db = {}
        if os.path.exists(LOCAL_LOANS_PATH):
            try:
                with open(LOCAL_LOANS_PATH, "r", encoding="utf-8") as f:
                    db = json.load(f)
            except Exception:
                db = {}
                
        loans = db.get(user_id, [])
        updated = False
        
        # Locate matching active loan
        for loan in loans:
            l_id = loan.get("loan_id")
            l_name = (loan.get("lender_name") or "").strip().lower()
            status = loan.get("status", "active")
            match = False
            if loan_id is not None:
                match = (l_id == loan_id)
            else:
                match = (l_name == lender_name.strip().lower() and status == "active")
                
            if match:
                # Ensure defaults present
                curr_paid = int(loan.get("emis_paid", 0))
                curr_amt = float(loan.get("total_amount_paid", 0.0))
                tenure = int(loan.get("tenure_months", 1))
                emi_amount = float(loan.get("emi_amount", 0.0))
                
                new_paid = curr_paid + 1
                new_amt = curr_amt + amount_paid
                total_obligation = emi_amount * tenure
                rem_balance = max(0.0, total_obligation - new_amt)
                
                loan["emis_paid"] = new_paid
                loan["total_amount_paid"] = new_amt
                loan["amount_remaining"] = rem_balance
                
                if rem_balance <= 0.01 or new_paid >= tenure:
                    loan["status"] = "paid_off"
                    
                updated = True
                break
                
        if updated:
            db[user_id] = loans
            with open(LOCAL_LOANS_PATH, "w", encoding="utf-8") as f:
                json.dump(db, f, indent=2, ensure_ascii=False)
            return True
            
        logger.warning(f"No active local loan found for lender '{lender_name}' to record payment.")
        return False
    except Exception as exc:
        logger.error(f"Failed to record local EMI payment: {str(exc)}")
        return False


def save_loan(
    user_id: str,
    lender_name: str,
    principal: float,
    interest_rate_percent: float,
    tenure_months: int,
    emi_amount: float,
    emi_payment_day: int,
) -> bool:
    """
    Persists loan detail parameters under users/{user_id}/loans in Firestore.
    Falls back to a local JSON file if Firestore client is disabled or fails.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _save_loan_local(
            user_id, lender_name, principal, interest_rate_percent,
            tenure_months, emi_amount, emi_payment_day
        )
    try:
        # Check if duplicate exists before saving in Firestore
        existing = get_loans(user_id)
        for loan in existing:
            l_name = (loan.get("lender_name") or "").strip().lower()
            if (
                l_name == lender_name.strip().lower()
                and abs(float(loan.get("principal") or 0.0) - principal) < 0.01
                and abs(float(loan.get("interest_rate_percent") or 0.0) - interest_rate_percent) < 0.01
                and int(loan.get("tenure_months") or 0) == tenure_months
                and abs(float(loan.get("emi_amount") or 0.0) - emi_amount) < 0.01
                and int(loan.get("emi_payment_day") or 0) == emi_payment_day
            ):
                logger.info("Firestore loan duplicate detected. Skipping save.")
                return True

        user_ref = client.collection("users").document(user_id)
        user_ref.set(
            {
                "phone_number": user_id,
                "last_active": firestore.SERVER_TIMESTAMP,
            },
            merge=True,
        )
        
        loan_ref = user_ref.collection("loans").document()
        payload = {
            "lender_name": lender_name,
            "principal": principal,
            "interest_rate_percent": interest_rate_percent,
            "tenure_months": tenure_months,
            "emi_amount": emi_amount,
            "emi_payment_day": emi_payment_day,
            "emis_paid": 0,
            "total_amount_paid": 0.0,
            "amount_remaining": emi_amount * tenure_months,
            "status": "active",
            "timestamp": firestore.SERVER_TIMESTAMP,
        }
        loan_ref.set(payload)
        return True
    except Exception as exc:
        logger.warning(
            f"Firestore save_loan failed: {str(exc)}. Switching to local file fallback."
        )
        _firestore_disabled = True
        return _save_loan_local(
            user_id, lender_name, principal, interest_rate_percent,
            tenure_months, emi_amount, emi_payment_day
        )


def get_loans(user_id: str) -> list[dict[str, Any]]:
    """
    Retrieves saved loans list for a user, sorted by timestamp descending.
    Falls back to a local JSON file if Firestore client is disabled or fails.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _get_loans_local(user_id)
    try:
        user_ref = client.collection("users").document(user_id)
        loans_ref = user_ref.collection("loans")
        query = loans_ref.order_by("timestamp", direction=firestore.Query.DESCENDING)
        docs = query.stream()
        
        loans = []
        for doc in docs:
            data = doc.to_dict()
            data["loan_id"] = doc.id
            ts = data.get("timestamp")
            if ts:
                try:
                    data["timestamp"] = ts.isoformat()
                except AttributeError:
                    data["timestamp"] = str(ts)
            else:
                data["timestamp"] = ""
            loans.append(data)
        return deduplicate_loans_list(loans)
    except Exception as exc:
        logger.warning(
            f"Firestore get_loans failed: {str(exc)}. Switching to local file fallback."
        )
        _firestore_disabled = True
        return _get_loans_local(user_id)


def record_emi_payment(user_id: str, lender_name: str, amount_paid: float, loan_id: str | None = None) -> bool:
    """
    Records an EMI payment on an active loan.
    Increments emis_paid, updates total_amount_paid, and recalculates amount_remaining.
    If fully paid off, updates status to "paid_off".
    Falls back to local file database.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _record_emi_payment_local(user_id, lender_name, amount_paid, loan_id)
        
    try:
        user_ref = client.collection("users").document(user_id)
        loans_ref = user_ref.collection("loans")
        
        target_doc = None
        target_data = None
        
        if loan_id is not None:
            doc_ref = loans_ref.document(loan_id)
            doc_snap = doc_ref.get()
            if doc_snap.exists:
                target_doc = doc_ref
                target_data = doc_snap.to_dict()
        else:
            docs = loans_ref.stream()
            for doc in docs:
                data = doc.to_dict()
                l_name = (data.get("lender_name") or "").strip().lower()
                status = data.get("status", "active")
                if l_name == lender_name.strip().lower() and status == "active":
                    target_doc = doc.reference
                    target_data = data
                    break
                
        if target_doc is not None and target_data is not None:
            emis_paid = int(target_data.get("emis_paid", 0)) + 1
            total_paid = float(target_data.get("total_amount_paid", 0.0)) + amount_paid
            tenure = int(target_data.get("tenure_months", 1))
            emi_amount = float(target_data.get("emi_amount", 0.0))
            
            total_obligation = emi_amount * tenure
            rem_balance = max(0.0, total_obligation - total_paid)
            
            payload = {
                "emis_paid": emis_paid,
                "total_amount_paid": total_paid,
                "amount_remaining": rem_balance,
            }
            if rem_balance <= 0.01 or emis_paid >= tenure:
                payload["status"] = "paid_off"
                
            target_doc.update(payload)
            return True
            
        logger.warning(f"No active Firestore loan found for lender '{lender_name}' (loan_id={loan_id}) to record payment.")
        return _record_emi_payment_local(user_id, lender_name, amount_paid, loan_id)
    except Exception as exc:
        logger.warning(f"Firestore record_emi_payment failed: {str(exc)}. Switching to local fallback.")
        _firestore_disabled = True
        return _record_emi_payment_local(user_id, lender_name, amount_paid, loan_id)


def _save_commitment_local(
    user_id: str,
    name: str,
    amount: float,
    due_day: int,
    frequency: str = "monthly",
) -> bool:
    try:
        os.makedirs(os.path.dirname(LOCAL_COMMITMENTS_PATH), exist_ok=True)
        db = {}
        if os.path.exists(LOCAL_COMMITMENTS_PATH):
            try:
                with open(LOCAL_COMMITMENTS_PATH, "r", encoding="utf-8") as f:
                    db = json.load(f)
            except Exception:
                db = {}

        # Check if duplicate exists
        existing = db.get(user_id, [])
        for comm in existing:
            c_name = (comm.get("name") or "").strip().lower()
            if (
                c_name == name.strip().lower()
                and abs(float(comm.get("amount") or 0.0) - amount) < 0.01
                and int(comm.get("due_day") or 0) == due_day
                and comm.get("frequency") == frequency
                and comm.get("status", "active") == "active"
            ):
                logger.info("Local commitment duplicate detected. Skipping save.")
                return True

        import uuid
        payload = {
            "commitment_id": str(uuid.uuid4()),
            "name": name,
            "amount": amount,
            "due_day": due_day,
            "frequency": frequency,
            "status": "active",
            "timestamp": datetime.utcnow().isoformat(),
        }

        if user_id not in db:
            db[user_id] = []
        db[user_id].append(payload)

        with open(LOCAL_COMMITMENTS_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        return True
    except Exception as exc:
        logger.error(f"Failed to save local commitment: {str(exc)}")
        return False


def _get_commitments_local(user_id: str) -> list[dict[str, Any]]:
    try:
        if not os.path.exists(LOCAL_COMMITMENTS_PATH):
            return []
        with open(LOCAL_COMMITMENTS_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
        return db.get(user_id, [])
    except Exception as exc:
        logger.error(f"Failed to load local commitments: {str(exc)}")
        return []


def _deactivate_commitment_local(user_id: str, name: str) -> bool:
    try:
        if not os.path.exists(LOCAL_COMMITMENTS_PATH):
            return False
        with open(LOCAL_COMMITMENTS_PATH, "r", encoding="utf-8") as f:
            db = json.load(f)
            
        commitments = db.get(user_id, [])
        updated = False
        for comm in commitments:
            if (comm.get("name") or "").strip().lower() == name.strip().lower() and comm.get("status", "active") == "active":
                comm["status"] = "cancelled"
                updated = True
                
        if updated:
            db[user_id] = commitments
            with open(LOCAL_COMMITMENTS_PATH, "w", encoding="utf-8") as f:
                json.dump(db, f, indent=2, ensure_ascii=False)
            return True
        return False
    except Exception as exc:
        logger.error(f"Failed to deactivate local commitment: {str(exc)}")
        return False


def save_commitment(
    user_id: str,
    name: str,
    amount: float,
    due_day: int,
    frequency: str = "monthly",
) -> bool:
    """
    Persists a recurring commitment under users/{user_id}/commitments in Firestore.
    Falls back to a local JSON file if Firestore client is disabled or fails.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _save_commitment_local(user_id, name, amount, due_day, frequency)
    try:
        # Check if duplicate exists before saving
        existing = get_commitments(user_id)
        for comm in existing:
            c_name = (comm.get("name") or "").strip().lower()
            if (
                c_name == name.strip().lower()
                and abs(float(comm.get("amount") or 0.0) - amount) < 0.01
                and int(comm.get("due_day") or 0) == due_day
                and comm.get("frequency") == frequency
                and comm.get("status", "active") == "active"
            ):
                logger.info("Firestore commitment duplicate detected. Skipping save.")
                return True

        user_ref = client.collection("users").document(user_id)
        user_ref.set(
            {
                "phone_number": user_id,
                "last_active": firestore.SERVER_TIMESTAMP,
            },
            merge=True,
        )

        comm_ref = user_ref.collection("commitments").document()
        payload = {
            "name": name,
            "amount": amount,
            "due_day": due_day,
            "frequency": frequency,
            "status": "active",
            "timestamp": firestore.SERVER_TIMESTAMP,
        }
        comm_ref.set(payload)
        return True
    except Exception as exc:
        logger.warning(
            f"Firestore save_commitment failed: {str(exc)}. Switching to local file fallback."
        )
        _firestore_disabled = True
        return _save_commitment_local(user_id, name, amount, due_day, frequency)


def get_commitments(user_id: str) -> list[dict[str, Any]]:
    """
    Retrieves recurring commitments list for a user.
    Falls back to a local JSON file if Firestore client is disabled or fails.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _get_commitments_local(user_id)
    try:
        user_ref = client.collection("users").document(user_id)
        comm_ref = user_ref.collection("commitments")
        query = comm_ref.order_by("timestamp", direction=firestore.Query.DESCENDING)
        docs = query.stream()

        commitments = []
        for doc in docs:
            data = doc.to_dict()
            data["commitment_id"] = doc.id
            ts = data.get("timestamp")
            if ts:
                try:
                    data["timestamp"] = ts.isoformat()
                except AttributeError:
                    data["timestamp"] = str(ts)
            else:
                data["timestamp"] = ""
            commitments.append(data)
        return commitments
    except Exception as exc:
        logger.warning(
            f"Firestore get_commitments failed: {str(exc)}. Switching to local file fallback."
        )
        _firestore_disabled = True
        return _get_commitments_local(user_id)


def deactivate_commitment(user_id: str, name: str) -> bool:
    """
    Deactivates (marks as cancelled) a recurring commitment by name for a user.
    Falls back to local file database if Firestore fails/is disabled.
    """
    global _firestore_disabled
    client = get_firestore_client()
    if not client:
        return _deactivate_commitment_local(user_id, name)
    try:
        user_ref = client.collection("users").document(user_id)
        comm_ref = user_ref.collection("commitments")
        docs = comm_ref.where("status", "==", "active").stream()
        
        updated = False
        for doc in docs:
            data = doc.to_dict()
            c_name = (data.get("name") or "").strip().lower()
            if c_name == name.strip().lower():
                doc.reference.update({"status": "cancelled"})
                updated = True
                
        if updated:
            return True
            
        logger.warning(f"No active Firestore commitment found for '{name}' to deactivate.")
        return _deactivate_commitment_local(user_id, name)
    except Exception as exc:
        logger.warning(f"Firestore deactivate_commitment failed: {str(exc)}. Switching to local fallback.")
        _firestore_disabled = True
        return _deactivate_commitment_local(user_id, name)






