from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_agent_history_success():
    mock_history = [
        {
            "sender": "user",
            "text": "Hello there",
            "timestamp": "2026-06-20T14:00:00",
        },
        {
            "sender": "agent",
            "text": "Hi, how can I help you?",
            "timestamp": "2026-06-20T14:00:01",
            "intent": "unknown",
            "suggested_skills": [],
        }
    ]

    with patch("app.services.firestore_client.get_chat_history") as mock_get_history:
        mock_get_history.return_value = mock_history
        
        response = client.get("/api/v1/agent/history/+1234567890?limit=5")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["user_id"] == "+1234567890"
        assert len(data["history"]) == 2
        assert data["history"][0]["sender"] == "user"
        assert data["history"][1]["text"] == "Hi, how can I help you?"
        mock_get_history.assert_called_once_with("+1234567890", limit=5)
