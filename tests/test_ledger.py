from unittest.mock import patch, call
from fastapi.testclient import TestClient

from app.main import app
from app.agent.orchestrator import handle_text_message
from app.agent.schemas import AgentTextRequest

client = TestClient(app)


def test_get_ledger_api_success():
    mock_ledger_data = [
        {
            "type": "income",
            "amount": 1000.0,
            "currency": "INR",
            "category": "sales",
            "comment": "sold chai",
            "timestamp": "2026-06-20T14:00:00",
        },
        {
            "type": "expense",
            "amount": 150.0,
            "currency": "INR",
            "category": "milk",
            "comment": "bought milk",
            "timestamp": "2026-06-20T14:05:00",
        }
    ]

    with patch("app.api.ledger.get_ledger_entries") as mock_get_entries:
        mock_get_entries.return_value = mock_ledger_data
        
        response = client.get("/api/v1/ledger/+12345?limit=10")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["user_id"] == "+12345"
        assert len(data["ledger"]) == 2
        assert data["ledger"][0]["type"] == "income"
        assert data["ledger"][1]["amount"] == 150.0
        mock_get_entries.assert_called_once_with("+12345", limit=5000)


@patch("app.agent.orchestrator.firestore_client")
@patch("app.agent.orchestrator.parse_bookkeeping_entry")
def test_orchestrator_saves_bookkeeping_ledger_entry(mock_parse_entry, mock_firestore):
    from app.skills.bookkeeping import BookkeepingParseResponse
    
    # Mock LLM orchestrator classification to bookkeeping
    mock_classify_response = """
    {
      "intent": "bookkeeping",
      "language": "hi-en",
      "suggested_skills": ["bookkeeping"],
      "response": "Processing bookkeeping entry..."
    }
    """
    
    # Mock parsing of the bookkeeping message
    mock_parse_entry.return_value = BookkeepingParseResponse(
        type="income",
        amount=500.0,
        currency="INR",
        category="tea_sales",
        raw_text="chai bechi 500"
    )

    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_classify_response
        
        request = AgentTextRequest(
            user_id="+12345",
            language="hi-en",
            message="aaj dukan pe 500 ki chai bechi"
        )
        
        response = handle_text_message(request)
        
        # Verify orchestrator classified bookkeeping and modified response text
        assert response.intent == "bookkeeping"
        assert "Aapka bookkeeping record save kar liya gaya hai" in response.response
        assert "income (kamai)" in response.response
        assert "₹500" in response.response
        assert "tea_sales" in response.response
        
        # Verify save_ledger_entry was called
        mock_firestore.save_ledger_entry.assert_called_once_with(
            user_id="+12345",
            type="income",
            amount=500.0,
            category="tea_sales",
            comment="aaj dukan pe 500 ki chai bechi"
        )


def test_read_ledger_api_filters():
    mock_ledger_data = [
        {
            "type": "income",
            "amount": 1000.0,
            "currency": "INR",
            "category": "sales",
            "comment": "chai bechi",
            "timestamp": "2026-06-20T14:00:00",
        },
        {
            "type": "expense",
            "amount": 150.0,
            "currency": "INR",
            "category": "milk",
            "comment": "doodh liya",
            "timestamp": "2026-05-15T14:05:00",
        }
    ]

    with patch("app.api.ledger.get_ledger_entries") as mock_get_entries:
        mock_get_entries.return_value = mock_ledger_data
        
        # Test limit filter (returns the latest N entries after sorting, which since it's already sorted, returns the last 1)
        response = client.get("/api/v1/ledger/+12345?limit=1")
        assert response.status_code == 200
        data = response.json()
        assert len(data["ledger"]) == 1
        assert data["ledger"][0]["amount"] == 1000.0
        
        # Test month filter
        response = client.get("/api/v1/ledger/+12345?month=5")
        assert response.status_code == 200
        data = response.json()
        assert len(data["ledger"]) == 1
        assert "doodh liya" in data["ledger"][0]["comment"]
        
        # Test year filter
        response = client.get("/api/v1/ledger/+12345?year=2026")
        assert response.status_code == 200
        data = response.json()
        assert len(data["ledger"]) == 2


def test_read_ledger_includes_upcoming_loans():
    mock_ledger_data = [
        {
            "type": "income",
            "amount": 1000.0,
            "currency": "INR",
            "category": "sales",
            "comment": "sold chai",
            "timestamp": "2026-06-20T14:00:00",
        }
    ]
    mock_loans_data = [
        {
            "lender_name": "Test Lender",
            "emi_amount": 5000.0,
            "emi_payment_day": 15
        }
    ]

    with patch("app.api.ledger.get_ledger_entries") as mock_get_entries, \
         patch("app.api.ledger.get_loans") as mock_get_loans:
        
        mock_get_entries.return_value = mock_ledger_data
        mock_get_loans.return_value = mock_loans_data

        response = client.get("/api/v1/ledger/+12345")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["user_id"] == "+12345"
        
        # Verify both realized and upcoming entries are present
        assert len(data["ledger"]) == 2
        
        # Realized totals should NOT include upcoming emi
        assert data["totals"]["income"] == 1000.0
        assert data["totals"]["expense"] == 0.0
        assert data["totals"]["balance"] == 1000.0
        
        # Upcoming emi totals should be correctly calculated and returned
        assert data["totals"]["upcoming_emi"] == 5000.0
        
        # Verify the virtual upcoming entry structure
        upcoming = [x for x in data["ledger"] if x["type"] == "upcoming_expense"]
        assert len(upcoming) == 1
        assert upcoming[0]["amount"] == 5000.0
        assert upcoming[0]["category"] == "EMI (Upcoming)"
        assert "Upcoming EMI to Test Lender" in upcoming[0]["comment"]
        assert "timestamp" in upcoming[0]


def test_upcoming_loans_filtering_rules():
    from datetime import datetime
    now = datetime.utcnow()
    
    mock_ledger_data = [
        # Already paid EMI to "Maharashtra Bank" in current month
        {
            "type": "expense",
            "amount": 2000.0,
            "currency": "INR",
            "category": "EMI Payment",
            "comment": "EMI payment of ₹2000.00 to Maharashtra Bank",
            "timestamp": f"{now.year:04d}-{now.month:02d}-10T12:00:00",
        },
        # Regular income
        {
            "type": "income",
            "amount": 5000.0,
            "currency": "INR",
            "category": "sales",
            "comment": "vegetable sales",
            "timestamp": f"{now.year:04d}-{now.month:02d}-11T12:00:00",
        }
    ]
    mock_loans_data = [
        # Loan 1: Maharashtra Bank (Active, but already paid this month -> should be skipped)
        {
            "lender_name": "Maharashtra Bank",
            "emi_amount": 2000.0,
            "emi_payment_day": 10,
            "status": "active"
        },
        # Loan 2: Bajaj Finserv (Active, unpaid this month -> should be included)
        {
            "lender_name": "Bajaj Finserv",
            "emi_amount": 4000.0,
            "emi_payment_day": 15,
            "status": "active"
        },
        # Loan 3: HDFC Bank (Paid off -> should be skipped)
        {
            "lender_name": "HDFC Bank",
            "emi_amount": 3000.0,
            "emi_payment_day": 5,
            "status": "paid_off"
        }
    ]

    with patch("app.api.ledger.get_ledger_entries") as mock_get_entries, \
         patch("app.api.ledger.get_loans") as mock_get_loans:
        
        mock_get_entries.return_value = mock_ledger_data
        mock_get_loans.return_value = mock_loans_data

        response = client.get("/api/v1/ledger/+12345")

        assert response.status_code == 200
        data = response.json()
        
        # Verify totals
        assert data["totals"]["upcoming_emi"] == 4000.0  # Only Bajaj Finserv (4000) is upcoming
        
        upcoming = [x for x in data["ledger"] if x["type"] == "upcoming_expense"]
        assert len(upcoming) == 1
        assert upcoming[0]["comment"] == "Upcoming EMI to Bajaj Finserv"
        assert upcoming[0]["amount"] == 4000.0
        
        # Verify the date is in the current month/year
        ts = upcoming[0]["timestamp"]
        date_part = ts.split("T")[0]
        parts = date_part.split("-")
        assert int(parts[0]) == now.year
        assert int(parts[1]) == now.month



