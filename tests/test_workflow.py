from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_consent_token_collect_and_decide_workflow():
    created = client.post(
        "/loan-applications",
        json={
            "user_id": "user_123",
            "amount": 25000,
            "requested_banks": ["bank_a", "bank_b", "bank_c"],
            "requested_scopes": ["balances", "transactions", "credit_behavior"],
        },
    )
    assert created.status_code == 201
    application = created.json()

    approved = client.post(
        f"/consents/{application['consent_id']}/approve",
        json={"user_id": "user_123", "approve": True},
    )
    assert approved.status_code == 200
    code = approved.json()["authorization_code"]

    token_response = client.post(
        "/oauth/token",
        json={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": "bank_d",
            "client_secret": "bank-d-client-secret",
        },
    )
    assert token_response.status_code == 200
    access_token = token_response.json()["access_token"]

    direct_bank_call = client.get(
        "/banks/bank_a/users/user_123/financial-data",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert direct_bank_call.status_code == 200
    assert direct_bank_call.json()["bank_id"] == "bank_a"

    bank_verification = client.get(
        "/banks/bank_a/consents/verify",
        params={"user_id": "user_123"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert bank_verification.status_code == 200
    verification_body = bank_verification.json()
    assert verification_body["verified"] is True
    assert verification_body["checks"]["consent_is_approved"] is True
    assert verification_body["checks"]["token_client_is_bank_d"] is True

    collected = client.post(
        f"/bank-d/loan-applications/{application['id']}/collect-data",
        headers={
            "Authorization": f"Bearer {access_token}",
            "X-Bank-D-API-Key": "bank-d-service-key",
        },
    )
    assert collected.status_code == 200
    assert sorted(collected.json()["collected_data"].keys()) == ["bank_a", "bank_b", "bank_c"]

    decision = client.post(
        f"/bank-d/loan-applications/{application['id']}/decision",
        headers={"X-Bank-D-API-Key": "bank-d-service-key"},
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "approved"


def test_bank_d_cannot_fetch_other_users_data_with_user_123_token():
    created = client.post("/loan-applications", json={"user_id": "user_123", "amount": 1000})
    application = created.json()
    approved = client.post(
        f"/consents/{application['consent_id']}/approve",
        json={"user_id": "user_123", "approve": True},
    )
    token_response = client.post(
        "/oauth/token",
        json={
            "grant_type": "authorization_code",
            "code": approved.json()["authorization_code"],
            "client_id": "bank_d",
            "client_secret": "bank-d-client-secret",
        },
    )
    access_token = token_response.json()["access_token"]

    response = client.get(
        "/banks/bank_a/users/other_user/financial-data",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 403


def test_docs_include_one_click_full_workflow():
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    body = schema.json()
    assert "/demo/full-workflow" in body["paths"]
    assert body["paths"]["/demo/full-workflow"]["post"]["tags"] == ["0. Full Demo Workflow"]


def test_one_click_full_workflow_endpoint():
    response = client.post(
        "/demo/full-workflow",
        json={
            "user_id": "user_123",
            "amount": 25000,
            "requested_banks": ["bank_a", "bank_b", "bank_c"],
            "requested_scopes": ["balances", "transactions", "credit_behavior"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["step_2_user_consent"]["authorization_code"].startswith("code_")
    assert body["step_3_bank_d_token"]["token_type"] == "Bearer"
    assert len(body["step_4_banks_verify_consent"]) == 3
    assert all(item["verified"] for item in body["step_4_banks_verify_consent"])
    assert body["step_6_loan_decision"]["status"] == "approved"
