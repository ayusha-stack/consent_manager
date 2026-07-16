from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from app.config import settings
from app.models import BankId, ConsentRequest, ConsentStatus, LoanApplication, LoanStatus


CLIENTS = {
    "bank_d": {
        "name": "Bank D Lending",
        "secret": "bank-d-client-secret",
        "allowed_scopes": {"balances", "transactions", "credit_behavior"},
        "allowed_banks": {BankId.bank_a, BankId.bank_b, BankId.bank_c},
    }
}

USER_BANK_DATA: dict[str, dict[BankId, dict[str, Any]]] = {
    "user_123": {
        BankId.bank_a: {
            "balances": {"checking": 5400.30, "savings": 12200.00},
            "transactions": [
                {"date": "2026-05-01", "description": "Payroll", "amount": 5200.00},
                {"date": "2026-05-04", "description": "Rent", "amount": -1800.00},
            ],
            "credit_behavior": {"missed_payments_12m": 0, "overdrafts_12m": 1},
        },
        BankId.bank_b: {
            "balances": {"checking": 1280.12, "credit_card": -750.25},
            "transactions": [
                {"date": "2026-05-02", "description": "Groceries", "amount": -114.35},
                {"date": "2026-05-06", "description": "Card Payment", "amount": -500.00},
            ],
            "credit_behavior": {"missed_payments_12m": 0, "overdrafts_12m": 0},
        },
        BankId.bank_c: {
            "balances": {"brokerage_cash": 3200.00},
            "transactions": [
                {"date": "2026-04-29", "description": "Dividend", "amount": 82.17},
                {"date": "2026-05-09", "description": "ETF Purchase", "amount": -1000.00},
            ],
            "credit_behavior": {"missed_payments_12m": 1, "overdrafts_12m": 0},
        },
    }
}

consents: dict[str, ConsentRequest] = {}
loan_applications: dict[str, LoanApplication] = {}
issued_tokens: dict[str, dict[str, Any]] = {}


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


def create_consent(user_id: str, client_id: str, banks: list[BankId], scopes: list[str]) -> ConsentRequest:
    consent = ConsentRequest(
        id=new_id("consent"),
        user_id=user_id,
        client_id=client_id,
        requested_banks=banks,
        scopes=scopes,
        status=ConsentStatus.pending,
        created_at=utcnow(),
        expires_at=utcnow() + timedelta(days=30),
    )
    consents[consent.id] = consent
    return consent


def create_loan_application(user_id: str, amount: float, banks: list[BankId], scopes: list[str]) -> LoanApplication:
    consent = create_consent(user_id=user_id, client_id="bank_d", banks=banks, scopes=scopes)
    application = LoanApplication(
        id=new_id("loan"),
        user_id=user_id,
        amount=amount,
        requested_banks=banks,
        requested_scopes=scopes,
        consent_id=consent.id,
        status=LoanStatus.waiting_for_consent,
    )
    loan_applications[application.id] = application
    return application


def approve_or_deny_consent(consent: ConsentRequest, approve: bool) -> ConsentRequest:
    if approve:
        consent.status = ConsentStatus.approved
        consent.approved_at = utcnow()
        consent.authorization_code = new_id("code")
        consent.code_expires_at = utcnow() + timedelta(seconds=settings.auth_code_ttl_seconds)
        for application in loan_applications.values():
            if application.consent_id == consent.id:
                application.status = LoanStatus.ready_to_collect
    else:
        consent.status = ConsentStatus.denied
    consents[consent.id] = consent
    return consent
