import os
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app
from app.services import firestore_client

client = TestClient(app)


def test_save_and_get_loans_local():
    test_db_path = "app/data/test_loans.json"
    with patch("app.services.firestore_client.LOCAL_LOANS_PATH", test_db_path):
        # Ensure clean state
        if os.path.exists(test_db_path):
            os.remove(test_db_path)

        try:
            # 1. Save loan
            saved = firestore_client.save_loan(
                user_id="+99999",
                lender_name="Test Bank",
                principal=100000.0,
                interest_rate_percent=10.5,
                tenure_months=24,
                emi_amount=4638.0,
                emi_payment_day=10
            )
            assert saved is True

            # 2. Get loan
            loans = firestore_client.get_loans("+99999")
            assert len(loans) == 1
            assert loans[0]["lender_name"] == "Test Bank"
            assert loans[0]["principal"] == 100000.0
            assert loans[0]["interest_rate_percent"] == 10.5
            assert loans[0]["tenure_months"] == 24
            assert loans[0]["emi_amount"] == 4638.0
            assert loans[0]["emi_payment_day"] == 10
            assert "loan_id" in loans[0]
        finally:
            if os.path.exists(test_db_path):
                os.remove(test_db_path)


def test_get_loans_api_success():
    mock_loans_data = [
        {
            "loan_id": "mock-uuid-12345",
            "lender_name": "SBI Bank",
            "principal": 50000.0,
            "interest_rate_percent": 12.0,
            "tenure_months": 12,
            "emi_amount": 4442.44,
            "emi_payment_day": 5,
            "timestamp": "2026-06-20T14:00:00",
        }
    ]

    with patch("app.api.loans.get_loans") as mock_get_loans:
        mock_get_loans.return_value = mock_loans_data

        response = client.get("/api/v1/loans/+12345")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["user_id"] == "+12345"
        assert len(data["loans"]) == 1
        assert data["loans"][0]["lender_name"] == "SBI Bank"
        assert data["loans"][0]["principal"] == 50000.0
        assert data["loans"][0]["emi_payment_day"] == 5
        mock_get_loans.assert_called_once_with("+12345")


def test_loan_save_deduplication():
    test_db_path = "app/data/test_loans_dup.json"
    with patch("app.services.firestore_client.LOCAL_LOANS_PATH", test_db_path):
        if os.path.exists(test_db_path):
            os.remove(test_db_path)

        try:
            # Save the same loan twice
            s1 = firestore_client.save_loan(
                user_id="+88888",
                lender_name="Deduplicate Bank",
                principal=50000.0,
                interest_rate_percent=12.0,
                tenure_months=12,
                emi_amount=4500.0,
                emi_payment_day=5
            )
            s2 = firestore_client.save_loan(
                user_id="+88888",
                lender_name="Deduplicate Bank",
                principal=50000.0,
                interest_rate_percent=12.0,
                tenure_months=12,
                emi_amount=4500.0,
                emi_payment_day=5
            )
            
            assert s1 is True
            assert s2 is True

            # Get loans and verify only 1 loan is returned
            loans = firestore_client.get_loans("+88888")
            assert len(loans) == 1
            assert loans[0]["lender_name"] == "Deduplicate Bank"
        finally:
            if os.path.exists(test_db_path):
                os.remove(test_db_path)

