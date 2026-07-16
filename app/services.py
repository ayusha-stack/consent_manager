from fastapi import HTTPException, status

from app.models import BankId, LoanDecision, LoanStatus
from app.security import require_bank_scope, verify_consent_for_bank
from app.store import USER_BANK_DATA, loan_applications


def get_bank_data(bank_id: BankId, user_id: str, token: dict) -> dict:
    verify_consent_for_bank(token, bank_id, user_id)

    for scope in token.get("scope", "").split():
        if scope in {"balances", "transactions", "credit_behavior"}:
            require_bank_scope(token, bank_id, user_id, scope)

    user_data = USER_BANK_DATA.get(user_id, {})
    bank_data = user_data.get(bank_id)
    if not bank_data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No account data at requested bank")

    response = {"bank_id": bank_id, "user_id": user_id}
    for scope in ["balances", "transactions", "credit_behavior"]:
        if scope in token.get("scope", "").split():
            response[scope] = bank_data[scope]
    return response


def decide_loan(application_id: str) -> LoanDecision:
    application = loan_applications[application_id]
    collected = application.collected_data
    if len(collected) < len(application.requested_banks):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Financial data has not been fully collected")

    total_positive_balances = 0.0
    missed_payments = 0
    overdrafts = 0
    for data in collected.values():
        total_positive_balances += sum(amount for amount in data.get("balances", {}).values() if amount > 0)
        behavior = data.get("credit_behavior", {})
        missed_payments += behavior.get("missed_payments_12m", 0)
        overdrafts += behavior.get("overdrafts_12m", 0)

    if missed_payments > 1:
        application.status = LoanStatus.declined
        reason = "Declined: too many missed payments in the last 12 months."
    elif total_positive_balances >= application.amount * 0.2 and overdrafts <= 2:
        application.status = LoanStatus.approved
        reason = "Approved: sufficient liquidity and acceptable credit behavior."
    else:
        application.status = LoanStatus.declined
        reason = "Declined: liquidity or overdraft risk is outside policy."

    application.decision_reason = reason
    loan_applications[application.id] = application
    return LoanDecision(
        application_id=application.id,
        status=application.status,
        reason=reason,
        collected_banks=list(collected.keys()),
    )
