import os
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app
from app.services import firestore_client

client = TestClient(app)


def test_save_and_get_commitments_local():
    test_db_path = "app/data/test_commitments.json"
    with patch("app.services.firestore_client.LOCAL_COMMITMENTS_PATH", test_db_path):
        if os.path.exists(test_db_path):
            os.remove(test_db_path)

        try:
            # 1. Save commitment
            saved = firestore_client.save_commitment(
                user_id="+99999",
                name="Equipment Rent",
                amount=1500.0,
                due_day=10,
                frequency="monthly"
            )
            assert saved is True

            # 2. Get commitment
            commitments = firestore_client.get_commitments("+99999")
            assert len(commitments) == 1
            assert commitments[0]["name"] == "Equipment Rent"
            assert commitments[0]["amount"] == 1500.0
            assert commitments[0]["due_day"] == 10
            assert commitments[0]["status"] == "active"
            assert "commitment_id" in commitments[0]
        finally:
            if os.path.exists(test_db_path):
                os.remove(test_db_path)


def test_deactivate_commitment_local():
    test_db_path = "app/data/test_commitments_deact.json"
    with patch("app.services.firestore_client.LOCAL_COMMITMENTS_PATH", test_db_path):
        if os.path.exists(test_db_path):
            os.remove(test_db_path)

        try:
            saved = firestore_client.save_commitment(
                user_id="+88888",
                name="Machine Lease",
                amount=2000.0,
                due_day=5
            )
            assert saved is True

            deactivated = firestore_client.deactivate_commitment("+88888", "Machine Lease")
            assert deactivated is True

            commitments = firestore_client.get_commitments("+88888")
            assert len(commitments) == 1
            assert commitments[0]["status"] == "cancelled"
        finally:
            if os.path.exists(test_db_path):
                os.remove(test_db_path)


def test_get_commitments_api():
    mock_commitments = [
        {
            "commitment_id": "mock-comm-id",
            "name": "Shop Rent",
            "amount": 5000.0,
            "due_day": 1,
            "frequency": "monthly",
            "status": "active"
        }
    ]
    with patch("app.api.commitments.get_commitments") as mock_get:
        mock_get.return_value = mock_commitments
        response = client.get("/api/v1/commitments/+12345")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert len(data["commitments"]) == 1
        assert data["commitments"][0]["name"] == "Shop Rent"
        assert data["commitments"][0]["amount"] == 5000.0


def test_deactivate_commitment_api():
    with patch("app.api.commitments.deactivate_commitment") as mock_deact:
        mock_deact.return_value = True
        payload = {
            "user_id": "+12345",
            "name": "Shop Rent"
        }
        response = client.post("/api/v1/commitments/deactivate", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        mock_deact.assert_called_once_with("+12345", "Shop Rent")
