import os
from unittest.mock import patch, call
from fastapi.testclient import TestClient

from app.main import app
from app.services import firestore_client
from app.agent.orchestrator import handle_text_message
from app.agent.schemas import AgentTextRequest

client = TestClient(app)


def test_emi_payment_initial_values_and_recording_local():
    test_db_path = "app/data/test_loans_emi.json"
    with patch("app.services.firestore_client.LOCAL_LOANS_PATH", test_db_path):
        if os.path.exists(test_db_path):
            os.remove(test_db_path)

        try:
            # 1. Save loan and verify tracking initialization
            saved = firestore_client.save_loan(
                user_id="+77777",
                lender_name="L&T Finance",
                principal=12000.0,
                interest_rate_percent=12.0,
                tenure_months=3,
                emi_amount=4000.0,
                emi_payment_day=15
            )
            assert saved is True

            loans = firestore_client.get_loans("+77777")
            assert len(loans) == 1
            loan = loans[0]
            assert loan["emis_paid"] == 0
            assert loan["total_amount_paid"] == 0.0
            assert loan["amount_remaining"] == 12000.0
            assert loan["status"] == "active"

            # 2. Record first EMI payment with specific loan ID
            updated = firestore_client.record_emi_payment(
                user_id="+77777",
                lender_name="L&T Finance",
                amount_paid=4000.0,
                loan_id=loan["loan_id"]
            )
            assert updated is True

            loans = firestore_client.get_loans("+77777")
            assert len(loans) == 1
            loan = loans[0]
            assert loan["emis_paid"] == 1
            assert loan["total_amount_paid"] == 4000.0
            assert loan["amount_remaining"] == 8000.0
            assert loan["status"] == "active"

            # 3. Record remaining EMI payments to verify paid off transition
            # Payment 2
            updated = firestore_client.record_emi_payment(
                user_id="+77777",
                lender_name="L&T Finance",
                amount_paid=4000.0,
                loan_id=loan["loan_id"]
            )
            assert updated is True
            # Payment 3 (fully paid)
            updated = firestore_client.record_emi_payment(
                user_id="+77777",
                lender_name="L&T Finance",
                amount_paid=4000.0,
                loan_id=loan["loan_id"]
            )
            assert updated is True

            loans = firestore_client.get_loans("+77777")
            assert len(loans) == 1
            loan = loans[0]
            assert loan["emis_paid"] == 3
            assert loan["total_amount_paid"] == 12000.0
            assert loan["amount_remaining"] == 0.0
            assert loan["status"] == "paid_off"

        finally:
            if os.path.exists(test_db_path):
                os.remove(test_db_path)


@patch("app.agent.orchestrator.firestore_client")
def test_orchestrator_emi_payment_asks_for_confirmation(mock_firestore):
    # Setup mocks
    mock_firestore.get_chat_history.return_value = []
    mock_firestore.get_loans.return_value = [
        {
            "loan_id": "lt-loan-1",
            "lender_name": "Bajaj Finserv",
            "principal": 60000.0,
            "emi_amount": 4000.0,
            "emis_paid": 1,
            "tenure_months": 15,
            "status": "active"
        }
    ]
    
    mock_response_json = """
    {
      "intent": "loan_audit",
      "language": "en",
      "suggested_skills": [],
      "response": "Sure, I have updated your loan details with the EMI payment.",
      "emi_payment": {
        "lender_name": "Bajaj Finserv",
        "emi_amount_paid": 4000.0
      }
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="I just paid ₹4000 EMI to Bajaj Finserv"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "loan_audit"
        assert response.emi_payment is None  # Extracted is set to None because we are prompting for confirmation
        assert "Confirming: Are you recording an EMI payment" in response.response
        assert "Bajaj Finserv loan" in response.response
        
        # Verify that record_emi_payment was NOT called yet
        mock_firestore.record_emi_payment.assert_not_called()


@patch("app.agent.orchestrator.firestore_client")
def test_orchestrator_emi_payment_saves_after_confirmation(mock_firestore):
    # Setup history where the agent asked for confirmation, and user replies "yes"
    mock_firestore.get_chat_history.return_value = [
        {"sender": "user", "text": "I just paid ₹4000 EMI to Bajaj Finserv"},
        {"sender": "agent", "text": "Confirming: Are you recording an EMI payment of ₹4,000.00 for your Bajaj Finserv loan?"}
    ]
    mock_firestore.get_loans.return_value = [
        {
            "loan_id": "lt-loan-1",
            "lender_name": "Bajaj Finserv",
            "principal": 60000.0,
            "emi_amount": 4000.0,
            "emis_paid": 1,
            "tenure_months": 15,
            "status": "active"
        }
    ]
    
    mock_response_json = """
    {
      "intent": "loan_audit",
      "language": "en",
      "suggested_skills": [],
      "response": "Thank you for confirming.",
      "emi_payment": {
        "lender_name": "Bajaj Finserv",
        "emi_amount_paid": 4000.0
      }
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        mock_firestore.record_emi_payment.return_value = True
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="Yes"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "loan_audit"
        assert "[System: EMI payment successfully recorded.]" in response.response
        
        # Verify that record_emi_payment was called with correct parameters including loan_id
        mock_firestore.record_emi_payment.assert_called_once_with(
            user_id="+12345",
            lender_name="Bajaj Finserv",
            amount_paid=4000.0,
            loan_id="lt-loan-1"
        )
        
        # Verify save_ledger_entry called
        mock_firestore.save_ledger_entry.assert_called_once_with(
            user_id="+12345",
            type="expense",
            amount=4000.0,
            category="EMI Payment",
            comment="EMI payment of ₹4000.00 to Bajaj Finserv"
        )


@patch("app.agent.orchestrator.firestore_client")
def test_orchestrator_emi_payment_disambiguates_multiple_loans(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    # User has two active loans with the same lender
    mock_firestore.get_loans.return_value = [
        {
            "loan_id": "loan-30k",
            "lender_name": "Bank of Maharashtra",
            "principal": 30000.0,
            "emi_amount": 2000.0,
            "tenure_months": 30,
            "status": "active"
        },
        {
            "loan_id": "loan-60k",
            "lender_name": "Bank of Maharashtra",
            "principal": 60000.0,
            "emi_amount": 4000.0,
            "tenure_months": 30,
            "status": "active"
        }
    ]
    
    mock_response_json = """
    {
      "intent": "loan_audit",
      "language": "en",
      "suggested_skills": [],
      "response": "Sure, updating your payment details.",
      "emi_payment": {
        "lender_name": "Bank of Maharashtra",
        "emi_amount_paid": 2000.0
      }
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="I paid ₹2000 to Bank of Maharashtra"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "loan_audit"
        assert response.emi_payment is None  # Extracted is set to None during selection
        assert "multiple active loans with Bank of Maharashtra" in response.response
        assert "1. Principal: ₹30,000" in response.response
        assert "2. Principal: ₹60,000" in response.response
        
        mock_firestore.record_emi_payment.assert_not_called()


@patch("app.agent.orchestrator.firestore_client")
def test_orchestrator_emi_payment_saves_after_choice(mock_firestore):
    # Setup history showing selection options, and user selects choice "1"
    mock_firestore.get_chat_history.return_value = [
        {"sender": "user", "text": "I paid ₹2000 to Bank of Maharashtra"},
        {"sender": "agent", "text": "You have multiple active loans with Bank of Maharashtra. Please select which loan: 1. Principal: ₹30,000... 2. Principal: ₹60,000..."}
    ]
    mock_firestore.get_loans.return_value = [
        {
            "loan_id": "loan-30k",
            "lender_name": "Bank of Maharashtra",
            "principal": 30000.0,
            "emi_amount": 2000.0,
            "tenure_months": 30,
            "status": "active"
        },
        {
            "loan_id": "loan-60k",
            "lender_name": "Bank of Maharashtra",
            "principal": 60000.0,
            "emi_amount": 4000.0,
            "tenure_months": 30,
            "status": "active"
        }
    ]
    
    mock_response_json = """
    {
      "intent": "loan_audit",
      "language": "en",
      "suggested_skills": [],
      "response": "Thank you.",
      "emi_payment": {
        "lender_name": "Bank of Maharashtra",
        "emi_amount_paid": 2000.0
      }
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        mock_firestore.record_emi_payment.return_value = True
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="1"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "loan_audit"
        assert "[System: EMI payment successfully recorded for loan 1.]" in response.response
        
        # Verify that record_emi_payment was called with correct loan_id matching index 0
        mock_firestore.record_emi_payment.assert_called_once_with(
            user_id="+12345",
            lender_name="Bank of Maharashtra",
            amount_paid=2000.0,
            loan_id="loan-30k"
        )
        
        # Verify save_ledger_entry called
        mock_firestore.save_ledger_entry.assert_called_once_with(
            user_id="+12345",
            type="expense",
            amount=2000.0,
            category="EMI Payment",
            comment="EMI payment of ₹2000.00 to Bank of Maharashtra"
        )
