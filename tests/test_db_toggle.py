from unittest.mock import patch
from app.services import firestore_client
from app.core.config import settings

def test_db_toggle_local():
    with patch.object(settings, 'use_local_db', True):
        # Even if we mock firestore.Client to be successful, get_firestore_client must return None
        with patch("google.cloud.firestore.Client") as mock_client:
            # Force _firestore_disabled to be False initially to isolate the toggle test
            with patch("app.services.firestore_client._firestore_disabled", False):
                client = firestore_client.get_firestore_client()
                assert client is None
                mock_client.assert_not_called()
                
                # The status should reflect local
                status = firestore_client.get_firestore_status()
                assert status["status"] == "local"
                assert "local database files" in status["message"]

def test_db_toggle_firestore():
    with patch.object(settings, 'use_local_db', False):
        # Force _firestore_disabled to be False initially to isolate the toggle test
        with patch("app.services.firestore_client._firestore_disabled", False):
            # If use_local_db is False and firestore client succeeds, it should return client
            with patch("google.cloud.firestore.Client") as mock_client:
                mock_instance = mock_client.return_value
                client = firestore_client.get_firestore_client()
                assert client == mock_instance
                mock_client.assert_called_once()
                
                status = firestore_client.get_firestore_status()
                assert status["status"] == "ok"
