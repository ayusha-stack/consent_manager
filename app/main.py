from datetime import UTC, datetime

import jwt
from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from fastapi.responses import RedirectResponse

from app.config import settings
from app.models import (
    BankDataResponse,
    BankId,
    ConsentApproval,
    ConsentRequest,
    ConsentStatus,
    ConsentVerificationResult,
    FullWorkflowResult,
    LoanApplication,
    LoanApplicationCreate,
    LoanDecision,
    TokenRequest,
    TokenResponse,
)
from app.security import (
    authenticate_client,
    decode_access_token,
    issue_access_token,
    require_bank_d_service,
    verify_consent_for_bank,
)
from app.services import decide_loan, get_bank_data
from app.store import CLIENTS, approve_or_deny_consent, consents, create_loan_application, issued_tokens, loan_applications

API_DESCRIPTION = """
This Swagger page shows the complete secure open-banking loan approval process.

## Whole Process

1. **Bank D creates a loan application** with the user, requested banks, and requested scopes.
2. **The unified consent layer creates a consent request** covering Banks A-C and requested scopes.
3. **The user explicitly approves consent** in the consent layer. Banks do not approve it; they verify it later.
4. **Bank D exchanges the code for an access token** using its own OAuth client credentials.
5. **Bank D calls Banks A-C** with the delegated bearer token.
6. **Each bank verifies consent using OAuth token claims**: issuer/signature, user subject, Bank D client identity, consent id, approved status, bank inclusion, and scopes.
7. **Only after verification, Banks A-C return authorized data**.
8. **Bank D collects the authorized data** and runs the loan decision policy.

For a one-click demo in Swagger, open **0. Full Demo Workflow** and run
`POST /demo/full-workflow`.

For the realistic step-by-step flow, run the endpoint groups in this order:
**1. Bank D Loan Application**, **2. Unified Consent**, **3. OAuth Token Exchange**,
**4. Banks A-C Consent Verification**, **5. Banks A-C Resource APIs**, then **6. Bank D Loan Processing**.

## What To Enter In Swagger

- `user_id`: use `user_123`.
- `requested_banks`: use `bank_a`, `bank_b`, `bank_c`.
- `requested_scopes`: use `balances`, `transactions`, `credit_behavior`.
- `consent_id`: copy it from the `POST /loan-applications` response.
- `authorization_code` / `code`: copy it from `POST /consents/{consent_id}/approve`.
- `client_id`: use `bank_d`.
- `client_secret`: use `bank-d-client-secret`. This is Bank D's pre-registered OAuth secret with the consent server, not a user password.
- Bearer token: copy `access_token` from `POST /oauth/token`, click **Authorize**, paste the token.
- `application_id`: copy `id` from the `POST /loan-applications` response.
- `X-Bank-D-API-Key`: use `bank-d-service-key` for Bank D processing endpoints.

## Fixed Demo Values vs Generated Values

Fixed values are already known before the flow starts:

- `user_id`: `user_123`
- `client_id`: `bank_d`
- `client_secret`: `bank-d-client-secret`
- `X-Bank-D-API-Key`: `bank-d-service-key`

Generated values come from earlier API responses:

- `application_id`: response field `id` from `POST /loan-applications`
- `consent_id`: response field `consent_id` from `POST /loan-applications`
- `code`: response field `authorization_code` from `POST /consents/{consent_id}/approve`
- Bearer token: response field `access_token` from `POST /oauth/token`
"""

OPENAPI_TAGS = [
    {
        "name": "0. Full Demo Workflow",
        "description": "One-click endpoint that performs the whole process and returns every step.",
    },
    {
        "name": "1. Bank D Loan Application",
        "description": "Bank D starts the loan request and asks the consent layer for authorized data access.",
    },
    {
        "name": "2. Unified Consent",
        "description": "The user reviews, approves, denies, or revokes consent for requested banks and scopes.",
    },
    {
        "name": "3. OAuth Token Exchange",
        "description": "Bank D proves its own client identity and exchanges a user-approved code for a delegated token.",
    },
    {
        "name": "4. Banks A-C Consent Verification",
        "description": "Each source bank verifies the OAuth token and approved consent before sharing data.",
    },
    {
        "name": "5. Banks A-C Resource APIs",
        "description": "Source banks validate the delegated token before returning balances, transactions, and credit behavior.",
    },
    {
        "name": "6. Bank D Loan Processing",
        "description": "Bank D collects authorized data and makes a loan decision.",
    },
    {"name": "System", "description": "Health and utility endpoints."},
]

app = FastAPI(
    title="Secure Open-Banking Loan Approval",
    version="0.1.0",
    description=API_DESCRIPTION,
    openapi_tags=OPENAPI_TAGS,
)


@app.get("/health", tags=["System"], summary="Check API health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get(
    "/demo/values",
    tags=["0. Full Demo Workflow"],
    summary="Show exactly what values to enter in Swagger",
    description=(
        "Use this as a cheat sheet while testing the docs. It separates fixed demo credentials from "
        "values generated during the consent and token flow."
    ),
)
def demo_values() -> dict[str, object]:
    return {
        "fixed_values_you_can_type": {
            "user_id": "user_123",
            "requested_banks": ["bank_a", "bank_b", "bank_c"],
            "requested_scopes": ["balances", "transactions", "credit_behavior"],
            "client_id": "bank_d",
            "client_secret": CLIENTS["bank_d"]["secret"],
            "x_bank_d_api_key": settings.bank_d_api_key,
        },
        "generated_values_to_copy_from_previous_responses": {
            "application_id": "Copy `id` from POST /loan-applications.",
            "consent_id": "Copy `consent_id` from POST /loan-applications.",
            "code": "Copy `authorization_code` from POST /consents/{consent_id}/approve.",
            "bearer_token": "Copy `access_token` from POST /oauth/token, then click Swagger Authorize.",
        },
        "plain_english": {
            "unified_consent": (
                "A central consent record saying user_123 allows Bank D to request specific data "
                "from Bank A, Bank B, and Bank C."
            ),
            "oauth_token_exchange": (
                "Bank D proves it is really Bank D using client_id/client_secret, then trades the "
                "user-approved authorization_code for an access_token."
            ),
            "bank_side_consent_verification": (
                "Banks A-C do not approve the consent. They verify the access_token against the approved consent "
                "before returning data."
            ),
            "client_secret": (
                "A pre-registered secret shared between Bank D and the consent server. "
                "It is not entered by the user and it is not the user's bank password."
            ),
        },
    }


@app.post(
    "/demo/full-workflow",
    response_model=FullWorkflowResult,
    tags=["0. Full Demo Workflow"],
    summary="Run the complete open-banking loan process",
    description=(
        "Creates a Bank D loan application, simulates user consent, exchanges the authorization code, "
        "collects authorized data from Banks A-C, and returns the final loan decision.\n\n"
        "Use this first if you want to see every generated value in one response. "
        "For demo input, use `user_id=user_123`, amount `25000`, banks `bank_a/bank_b/bank_c`, "
        "and scopes `balances/transactions/credit_behavior`."
    ),
)
def run_full_demo_workflow(payload: LoanApplicationCreate) -> FullWorkflowResult:
    application = create_application(payload)
    consent = consents[application.consent_id]
    approved_consent = approve_or_deny_consent(consent, approve=True)
    approved_consent_snapshot = approved_consent.model_copy(deep=True)
    token_response = exchange_authorization_code(
        TokenRequest(
            code=approved_consent.authorization_code or "",
            client_id="bank_d",
            client_secret=CLIENTS["bank_d"]["secret"],
        )
    )
    token_claims = jwt.decode(
        token_response.access_token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        issuer=settings.issuer,
    )
    bank_verifications = [
        verify_consent_for_bank(token_claims, bank_id, application.user_id)
        for bank_id in application.requested_banks
    ]
    for bank_id in application.requested_banks:
        application.collected_data[bank_id.value] = get_bank_data(bank_id, application.user_id, token_claims)
    loan_applications[application.id] = application
    decision = decide_loan(application.id)
    return FullWorkflowResult(
        step_1_loan_application=application,
        step_2_user_consent=approved_consent_snapshot,
        step_3_bank_d_token=token_response,
        step_4_banks_verify_consent=bank_verifications,
        step_5_collected_financial_data=application,
        step_6_loan_decision=decision,
    )


@app.post(
    "/loan-applications",
    response_model=LoanApplication,
    status_code=status.HTTP_201_CREATED,
    tags=["1. Bank D Loan Application"],
    summary="Step 1: Bank D creates a loan application and consent request",
    description=(
        "Enter the customer and requested data access here. The response gives you two important values:\n\n"
        "- `id`: use this later as `application_id` for Bank D collection and decision endpoints.\n"
        "- `consent_id`: use this next in the consent endpoints."
    ),
)
def create_application(payload: LoanApplicationCreate) -> LoanApplication:
    client = CLIENTS["bank_d"]
    if not set(payload.requested_scopes).issubset(client["allowed_scopes"]):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Requested scope is not allowed")
    if not set(payload.requested_banks).issubset(client["allowed_banks"]):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Requested bank is not allowed")
    return create_loan_application(
        user_id=payload.user_id,
        amount=payload.amount,
        banks=payload.requested_banks,
        scopes=payload.requested_scopes,
    )


@app.get(
    "/consents/{consent_id}",
    response_model=ConsentRequest,
    tags=["2. Unified Consent"],
    summary="Step 2a: Show the consent request to the user",
    description="Enter `consent_id` copied from the `POST /loan-applications` response.",
)
def get_consent(
    consent_id: str = Path(description="Copy `consent_id` from the loan application response.")
) -> ConsentRequest:
    consent = consents.get(consent_id)
    if not consent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consent request not found")
    return consent


@app.post(
    "/consents/{consent_id}/approve",
    response_model=ConsentRequest,
    tags=["2. Unified Consent"],
    summary="Step 2b: User approves or denies consent",
    description=(
        "Enter `consent_id` from the loan application response. In the body, enter the same `user_id` "
        "that owns the consent, usually `user_123` in this demo. Approval returns `authorization_code`, "
        "which is the `code` for `/oauth/token`."
    ),
)
def approve_consent(
    payload: ConsentApproval,
    consent_id: str = Path(description="Copy `consent_id` from the loan application response."),
) -> ConsentRequest:
    consent = consents.get(consent_id)
    if not consent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consent request not found")
    if consent.user_id != payload.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the owning user can approve consent")
    if consent.status != ConsentStatus.pending:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Consent is not pending")
    return approve_or_deny_consent(consent, approve=payload.approve)


@app.post(
    "/oauth/token",
    response_model=TokenResponse,
    tags=["3. OAuth Token Exchange"],
    summary="Step 3: Bank D exchanges the authorization code for a delegated token",
    description=(
        "Use this after consent approval. Enter:\n\n"
        "- `code`: copy `authorization_code` from the consent approval response.\n"
        "- `client_id`: `bank_d`.\n"
        "- `client_secret`: `bank-d-client-secret`.\n\n"
        "The response returns `access_token`. Click Swagger **Authorize** and paste that token before calling bank data endpoints."
    ),
)
def exchange_authorization_code(payload: TokenRequest) -> TokenResponse:
    if payload.grant_type != "authorization_code":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported grant type")
    authenticate_client(payload.client_id, payload.client_secret)
    consent = next((item for item in consents.values() if item.authorization_code == payload.code), None)
    if not consent:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid authorization code")
    if consent.client_id != payload.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Authorization code belongs to another client")
    if consent.status != ConsentStatus.approved:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Consent is not approved")
    if not consent.code_expires_at or consent.code_expires_at < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Authorization code expired")

    token = issue_access_token(consent.id)
    consent.authorization_code = None
    consent.code_expires_at = None
    consents[consent.id] = consent
    return TokenResponse(access_token=token, expires_in=settings.access_token_ttl_seconds, scope=" ".join(consent.scopes))


@app.post(
    "/consents/{consent_id}/revoke",
    tags=["2. Unified Consent"],
    summary="Revoke consent and deactivate related tokens",
    description="Enter `consent_id` from the loan application response and the owning `user_id`, usually `user_123`.",
)
def revoke_consent(
    payload: ConsentApproval,
    consent_id: str = Path(description="Copy `consent_id` from the loan application response."),
) -> dict[str, str]:
    consent = consents.get(consent_id)
    if not consent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consent request not found")
    if consent.user_id != payload.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the owning user can revoke consent")
    consent.status = ConsentStatus.revoked
    for token_state in issued_tokens.values():
        if token_state["consent_id"] == consent.id:
            token_state["active"] = False
    return {"status": "revoked"}


@app.get(
    "/banks/{bank_id}/consents/verify",
    response_model=ConsentVerificationResult,
    tags=["4. Banks A-C Consent Verification"],
    summary="Step 4: A bank verifies OAuth token claims against approved consent",
    description=(
        "Use this endpoint after `/oauth/token`. Click Swagger **Authorize** and paste the returned `access_token`. "
        "Then choose `bank_a`, `bank_b`, or `bank_c` and enter `user_123`. The response shows every consent check "
        "the bank performs before it releases financial data."
    ),
)
def verify_bank_consent(
    bank_id: BankId = Path(description="Bank verifying the consent: `bank_a`, `bank_b`, or `bank_c`."),
    user_id: str = Query(description="User whose data is requested. For the demo, use `user_123`."),
    token: dict = Depends(decode_access_token),
) -> ConsentVerificationResult:
    return verify_consent_for_bank(token, bank_id, user_id)


@app.get(
    "/banks/{bank_id}/users/{user_id}/financial-data",
    response_model=BankDataResponse,
    tags=["5. Banks A-C Resource APIs"],
    summary="Step 5: A source bank returns only user-authorized data",
    description=(
        "Before trying this endpoint, run `/oauth/token`, click Swagger **Authorize**, and paste the returned "
        "`access_token`. The bank first runs the same consent verification shown in "
        "`GET /banks/{bank_id}/consents/verify`, then returns only authorized data."
    ),
)
def read_financial_data(
    bank_id: BankId = Path(description="Use one of the banks authorized in consent: `bank_a`, `bank_b`, or `bank_c`."),
    user_id: str = Path(description="Use the same customer id as the token subject. For the demo, use `user_123`."),
    token: dict = Depends(decode_access_token),
) -> dict:
    return get_bank_data(bank_id=bank_id, user_id=user_id, token=token)


@app.post(
    "/bank-d/loan-applications/{application_id}/collect-data",
    response_model=LoanApplication,
    dependencies=[Depends(require_bank_d_service)],
    tags=["6. Bank D Loan Processing"],
    summary="Step 6a: Bank D collects authorized data from Banks A-C",
    description=(
        "Requires two credentials: paste the `/oauth/token` `access_token` into Swagger **Authorize**, and set "
        "`X-Bank-D-API-Key` to `bank-d-service-key`. Enter `application_id` copied from the loan application `id`."
    ),
)
def collect_open_banking_data(
    application_id: str = Path(description="Copy `id` from the loan application response."),
    token: dict = Depends(decode_access_token),
) -> LoanApplication:
    application = loan_applications.get(application_id)
    if not application:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Loan application not found")
    if token.get("consent_id") != application.consent_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token does not match application consent")
    for bank_id in application.requested_banks:
        application.collected_data[bank_id.value] = get_bank_data(bank_id, application.user_id, token)
    loan_applications[application.id] = application
    return application


@app.post(
    "/bank-d/loan-applications/{application_id}/decision",
    response_model=LoanDecision,
    dependencies=[Depends(require_bank_d_service)],
    tags=["6. Bank D Loan Processing"],
    summary="Step 6b: Bank D makes the loan decision",
    description=(
        "Set `X-Bank-D-API-Key` to `bank-d-service-key`. Enter `application_id` copied from the loan application `id`. "
        "Run collect-data before this endpoint."
    ),
)
def make_loan_decision(
    application_id: str = Path(description="Copy `id` from the loan application response.")
) -> LoanDecision:
    if application_id not in loan_applications:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Loan application not found")
    return decide_loan(application_id)


@app.get(
    "/bank-d/loan-applications/{application_id}",
    response_model=LoanApplication,
    tags=["6. Bank D Loan Processing"],
    summary="Read the current loan application state",
    description="Enter `application_id` copied from the loan application `id`.",
)
def get_application(
    application_id: str = Path(description="Copy `id` from the loan application response.")
) -> LoanApplication:
    application = loan_applications.get(application_id)
    if not application:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Loan application not found")
    return application
