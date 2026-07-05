from unittest.mock import patch, call
from app.agent.orchestrator import handle_text_message
from app.agent.schemas import AgentTextRequest


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_success(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    mock_response_json = """
    {
      "intent": "loan_audit",
      "language": "hi-en",
      "suggested_skills": ["rate_calculator", "red_flag_scanner"],
      "response": "Sure, I can audit that loan for you!"
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="Check my loan rates"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "loan_audit"
        assert response.language == "hi-en"
        assert "rate_calculator" in response.suggested_skills
        assert response.response == "Sure, I can audit that loan for you!"
        assert response.llm_fallback is False
        
        # Verify firestore saves both messages
        assert mock_firestore.save_message.call_count == 2
        mock_firestore.save_message.assert_has_calls([
            call(user_id="+12345", sender="user", text="Check my loan rates"),
            call(user_id="+12345", sender="agent", text="Sure, I can audit that loan for you!", intent="loan_audit", suggested_skills=["rate_calculator", "red_flag_scanner"])
        ])


@patch("app.agent.orchestrator.parse_bookkeeping_entry")
@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_fallback(mock_firestore, mock_parse_entry):
    mock_firestore.get_chat_history.return_value = []
    from app.skills.bookkeeping import BookkeepingParseResponse
    mock_parse_entry.return_value = BookkeepingParseResponse(
        type="income",
        amount=1200.0,
        currency="INR",
        category="Sales",
        raw_text="aaj dukan me 1200 ki chaye bechi"
    )

    # Force an exception to trigger the static keyword fallback
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.side_effect = Exception("API connection error")
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="aaj dukan me 1200 ki chaye bechi"
        )
        
        response = handle_text_message(request)
        
        # Static fallback rules should classify bookkeeping message
        assert response.intent == "bookkeeping"
        assert response.suggested_skills == ["bookkeeping"]
        assert "bookkeeping record save kar liya gaya hai" in response.response
        assert response.llm_fallback is True
        
        # Verify firestore saves fallback messages
        assert mock_firestore.save_message.call_count == 2
        mock_firestore.save_message.assert_has_calls([
            call(user_id="+12345", sender="user", text="aaj dukan me 1200 ki chaye bechi"),
            call(user_id="+12345", sender="agent", text=response.response, intent="bookkeeping", suggested_skills=["bookkeeping"])
        ])


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_ledger_intent(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    mock_response_json = """
    {
      "intent": "view_ledger",
      "language": "hi-en",
      "suggested_skills": [],
      "response": "Aapka transaction ledger statement load ho raha hai..."
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="Mera khata dikhana"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_ledger"
        assert response.language == "hi-en"
        assert response.suggested_skills == []
        assert response.response == "Aapka transaction ledger statement load ho raha hai..."
        assert response.llm_fallback is False
        
        # Verify firestore saves both messages
        assert mock_firestore.save_message.call_count == 2
        mock_firestore.save_message.assert_has_calls([
            call(user_id="+12345", sender="user", text="Mera khata dikhana"),
            call(user_id="+12345", sender="agent", text="Aapka transaction ledger statement load ho raha hai...", intent="view_ledger", suggested_skills=[])
        ])


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_ledger_fallback(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    # Force an exception to trigger the static keyword fallback
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.side_effect = Exception("API connection error")
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="mera khata dikhana"
        )
        
        response = handle_text_message(request)
        
        # Static fallback rules should classify bookkeeping message
        assert response.intent == "view_ledger"
        assert response.suggested_skills == []
        assert "transaction ledger statement" in response.response
        assert response.llm_fallback is True


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_ledger_dues_fallback(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.side_effect = Exception("API connection error")
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="kitne paise dene hai?"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_ledger"
        assert "transaction ledger statement" in response.response


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_ledger_kharach_fallback(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.side_effect = Exception("API connection error")
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="Kitna kharach hone wala hai?"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_ledger"
        assert "transaction ledger statement" in response.response


def test_extract_ledger_params_fallback():
    from app.agent.orchestrator import extract_ledger_params_fallback
    
    # 1. Test year only
    params = extract_ledger_params_fallback("show my transactions in 2026")
    assert params == {"year": 2026}
    
    # 2. Test count/limit
    params = extract_ledger_params_fallback("mera pichla 5 transactions")
    assert params == {"limit": 5}
    
    # 3. Test month
    params = extract_ledger_params_fallback("june ka khata")
    assert params == {"month": 6}
    
    # 4. Test date (month + day + year fallback)
    params = extract_ledger_params_fallback("transactions on 20 june 2026")
    assert params == {"date": "2026-06-20", "year": 2026, "month": 6}


@patch("app.agent.orchestrator.firestore_client")
def test_orchestrator_chat_history_injection(mock_firestore):
    mock_firestore.get_chat_history.return_value = [
        {"sender": "user", "text": "I want to check a loan"},
        {"sender": "agent", "text": "What is the lender's name?"}
    ]
    
    mock_response_json = """
    {
      "intent": "loan_audit",
      "language": "en",
      "suggested_skills": [],
      "response": "Lender name is SBI Bank",
      "loan_params": {
        "lender_name": "SBI Bank",
        "principal": null,
        "interest_rate_percent": null,
        "tenure_months": null,
        "emi_amount": null,
        "emi_payment_day": null
      }
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="SBI Bank"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "loan_audit"
        assert response.loan_params is not None
        assert response.loan_params["lender_name"] == "SBI Bank"
        
        # Verify get_chat_history was called
        mock_firestore.get_chat_history.assert_called_once_with("+12345", limit=10)
        
        # Verify prompt contained history
        called_prompt = instance.generate_text.call_args[0][0]
        assert "User: I want to check a loan" in called_prompt
        assert "Agent: What is the lender's name?" in called_prompt


@patch("app.agent.orchestrator.firestore_client")
def test_orchestrator_saves_loan_when_slots_complete(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    
    mock_response_json = """
    {
      "intent": "loan_audit",
      "language": "en",
      "suggested_skills": [],
      "response": "Great, I've got all the details!",
      "loan_params": {
        "lender_name": "SBI Bank",
        "principal": 50000.0,
        "interest_rate_percent": 12.0,
        "tenure_months": 12,
        "emi_amount": 4442.44,
        "emi_payment_day": 5
      }
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        mock_firestore.save_loan.return_value = True
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="5"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "loan_audit"
        assert "[System: Loan details successfully saved.]" in response.response
        
        # Verify save_loan was called with correct values
        mock_firestore.save_loan.assert_called_once_with(
            user_id="+12345",
            lender_name="SBI Bank",
            principal=50000.0,
            interest_rate_percent=12.0,
            tenure_months=12,
            emi_amount=4442.44,
            emi_payment_day=5
        )


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_loans_intent(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    mock_response_json = """
    {
      "intent": "view_loans",
      "language": "hi-en",
      "suggested_skills": [],
      "response": "Aapke active loans ki list load ho rahi hai..."
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="Show my loans"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_loans"
        assert response.response == "Aapke active loans ki list load ho rahi hai..."


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_commitments_intent(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    mock_response_json = """
    {
      "intent": "view_commitments",
      "language": "hi-en",
      "suggested_skills": [],
      "response": "Aapke recurring commitments ki list load ho rahi hai..."
    }
    """
    
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.return_value = mock_response_json
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="Show recurring commitments"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_commitments"
        assert response.response == "Aapke recurring commitments ki list load ho rahi hai..."


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_loans_fallback(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.side_effect = Exception("API error")
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="show my active loans"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_loans"
        assert "active loans" in response.response.lower()
        assert response.llm_fallback is True


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_commitments_fallback(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.side_effect = Exception("API error")
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="show my commitments list"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_commitments"
        assert "recurring commitments" in response.response.lower()
        assert response.llm_fallback is True


@patch("app.agent.orchestrator.firestore_client")
def test_handle_text_message_view_loans_hinglish_fallback(mock_firestore):
    mock_firestore.get_chat_history.return_value = []
    with patch("app.agent.orchestrator.GeminiClient") as MockGeminiClient:
        instance = MockGeminiClient.return_value
        instance.generate_text.side_effect = Exception("API error")
        
        request = AgentTextRequest(
            user_id="+12345",
            language="en",
            message="Kitne loan liye hai maine?"
        )
        
        response = handle_text_message(request)
        
        assert response.intent == "view_loans"
        assert "active loans" in response.response.lower()
        assert response.llm_fallback is True





