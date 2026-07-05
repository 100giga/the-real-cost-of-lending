from typing import Any, Optional
from fastapi import APIRouter
from app.services.firestore_client import get_ledger_entries, get_loans

router = APIRouter(prefix="/api/v1/ledger", tags=["ledger"])


def filter_ledger_entries(
    entries: list[dict[str, Any]],
    limit: Optional[int] = None,
    date: Optional[str] = None,
    month: Optional[int] = None,
    year: Optional[int] = None
) -> list[dict[str, Any]]:
    filtered = []
    for entry in entries:
        ts = entry.get("timestamp") or ""
        if not ts:
            continue
        try:
            # Timestamp format is typically YYYY-MM-DDTHH:MM:SS...
            entry_date = ts.split("T")[0]
            parts = entry_date.split("-")
            if len(parts) == 3:
                e_year = int(parts[0])
                e_month = int(parts[1])
                e_day = int(parts[2])
                
                if date and entry_date != date:
                    continue
                if month and e_month != month:
                    continue
                if year and e_year != year:
                    continue
            else:
                continue
        except Exception:
            continue
        filtered.append(entry)
        
    if limit is not None:
        return filtered[-limit:]
    return filtered


@router.get("/{user_id}")
def read_ledger(
    user_id: str,
    limit: Optional[int] = None,
    date: Optional[str] = None,
    month: Optional[int] = None,
    year: Optional[int] = None
):
    # Fetch a large window of entries to ensure we calculate consolidated totals accurately
    # and have enough history for custom queries.
    entries = get_ledger_entries(user_id, limit=5000)
    
    # Calculate consolidated totals across the user's entire history
    total_income = 0.0
    total_expense = 0.0
    for entry in entries:
        e_type = entry.get("type", "unknown").lower()
        amt = float(entry.get("amount", 0.0))
        if e_type == "income":
            total_income += amt
        elif e_type == "expense":
            total_expense += amt

    # Generate upcoming EMI entries from active loans
    from datetime import datetime
    now = datetime.utcnow()
    upcoming_entries = []
    try:
        loans = get_loans(user_id)
        for loan in loans:
            # Only process active loans
            if loan.get("status", "active") != "active":
                continue
                
            lender = loan.get("lender_name") or "Unknown Lender"
            emi = float(loan.get("emi_amount", 0.0))
            due_day = int(loan.get("emi_payment_day", 1))
            
            # Check if an EMI has already been paid for this lender in the current calendar month
            is_paid_this_month = False
            for entry in entries:
                e_type = entry.get("type", "unknown").lower()
                cat = entry.get("category") or ""
                comment = entry.get("comment") or ""
                ts = entry.get("timestamp") or ""
                try:
                    date_part = ts.split("T")[0]
                    parts = date_part.split("-")
                    if len(parts) == 3:
                        ey = int(parts[0])
                        em = int(parts[1])
                        if ey == now.year and em == now.month:
                            if e_type == "expense" and (cat == "EMI Payment" or "emi" in cat.lower()):
                                if lender.strip().lower() in comment.strip().lower():
                                    is_paid_this_month = True
                                    break
                except Exception:
                    pass
            
            if is_paid_this_month:
                # EMI already paid this month, omit from upcoming EMIs
                continue
                
            # Determine target due date in the current calendar month
            target_day = min(max(due_day, 1), 28)
            due_date = datetime(now.year, now.month, target_day)
            
            upcoming_entry = {
                "type": "upcoming_expense",
                "amount": emi,
                "currency": "INR",
                "category": "EMI (Upcoming)",
                "comment": f"Upcoming EMI to {lender}",
                "timestamp": due_date.isoformat()
            }
            upcoming_entries.append(upcoming_entry)
    except Exception:
        pass

    # Generate upcoming commitment entries from active recurring commitments
    try:
        from app.services.firestore_client import get_commitments
        comms = get_commitments(user_id)
        for comm in comms:
            if comm.get("status", "active") != "active":
                continue
                
            name = comm.get("name") or "Equipment Rent"
            amt = float(comm.get("amount", 0.0))
            due_day = int(comm.get("due_day", 1))
            
            # Check if this commitment has already been paid in the current calendar month
            is_paid_this_month = False
            for entry in entries:
                e_type = entry.get("type", "unknown").lower()
                cat = entry.get("category") or ""
                comment = entry.get("comment") or ""
                ts = entry.get("timestamp") or ""
                try:
                    date_part = ts.split("T")[0]
                    parts = date_part.split("-")
                    if len(parts) == 3:
                        ey = int(parts[0])
                        em = int(parts[1])
                        if ey == now.year and em == now.month:
                            if e_type == "expense":
                                # check if the commitment name is in category/comment/etc
                                if name.strip().lower() in comment.strip().lower() or name.strip().lower() in cat.strip().lower():
                                    is_paid_this_month = True
                                    break
                except Exception:
                    pass
            
            if is_paid_this_month:
                continue
                
            target_day = min(max(due_day, 1), 28)
            due_date = datetime(now.year, now.month, target_day)
            
            upcoming_entry = {
                "type": "upcoming_expense",
                "amount": amt,
                "currency": "INR",
                "category": "Commitment (Upcoming)",
                "comment": f"Upcoming commitment: {name}",
                "timestamp": due_date.isoformat()
            }
            upcoming_entries.append(upcoming_entry)
    except Exception:
        pass

    # Filter realized entries by date/month/year
    filtered_realized = filter_ledger_entries(entries, limit=None, date=date, month=month, year=year)
    
    # Sort realized entries chronologically ascending before slicing
    filtered_realized.sort(key=lambda x: x.get("timestamp") or "")
    
    # Filter upcoming entries by date/month/year
    filtered_upcoming = filter_ledger_entries(upcoming_entries, limit=None, date=date, month=month, year=year)
    
    # Apply limit/default-slicing only to realized entries
    if limit is not None:
        filtered_realized = filtered_realized[-limit:]
    else:
        has_filter = bool(date or month or year)
        if not has_filter:
            filtered_realized = filtered_realized[-30:]
            
    # Merge and sort chronologically ascending
    filtered = filtered_realized + filtered_upcoming
    filtered.sort(key=lambda x: x.get("timestamp") or "")
        
    upcoming_emi_sum = sum(e["amount"] for e in upcoming_entries if e["category"] == "EMI (Upcoming)")
    upcoming_comm_sum = sum(e["amount"] for e in upcoming_entries if e["category"] == "Commitment (Upcoming)")

    return {
        "status": "ok",
        "user_id": user_id,
        "ledger": filtered,
        "totals": {
            "income": total_income,
            "expense": total_expense,
            "balance": total_income - total_expense,
            "upcoming_emi": upcoming_emi_sum,
            "upcoming_commitment": upcoming_comm_sum,
            "upcoming_total": upcoming_emi_sum + upcoming_comm_sum
        }
    }



