from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class BankId(str, Enum):
    bank_a = "bank_a"
    bank_b = "bank_b"
    bank_c = "bank_c"


class ConsentStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    denied = "denied"
    revoked = "revoked"
    expired = "expired"


class LoanStatus(str, Enum):
    waiting_for_consent = "waiting_for_consent"
    ready_to_collect = "ready_to_collect"
    approved = "approved"
    declined = "declined"


class LoanApplicationCreate(BaseModel):
    user_id: str = Field(
        examples=["user_123"],
        description="Customer applying for the loan. Use `user_123` for the built-in demo data.",
    )
    amount: float = Field(
        gt=0,
        examples=[25000],
        description="Loan amount requested by the customer.",
    )
    requested_banks: list[BankId] = Field(
        default_factory=lambda: [BankId.bank_a, BankId.bank_b, BankId.bank_c],
        description="Banks where the customer has accounts and from which Bank D needs data.",
    )
    requested_scopes: list[str] = Field(
        default_factory=lambda: ["balances", "transactions", "credit_behavior"],
        description="Data types the user is asked to share. Allowed values: `balances`, `transactions`, `credit_behavior`.",
    )


class LoanApplication(BaseModel):
    id: str = Field(description="Loan application id. Copy this into Bank D processing endpoints as `application_id`.")
    user_id: str = Field(description="Customer id.")
    amount: float = Field(description="Requested loan amount.")
    requested_banks: list[BankId] = Field(description="Banks included in this consent request.")
    requested_scopes: list[str] = Field(description="Data scopes included in this consent request.")
    consent_id: str = Field(description="Consent id generated for this loan. Copy this into `/consents/{consent_id}` endpoints.")
    status: LoanStatus = Field(description="Current loan workflow status.")
    decision_reason: str | None = None
    collected_data: dict[str, Any] = Field(default_factory=dict)


class ConsentRequest(BaseModel):
    id: str = Field(description="Consent id. Comes from the loan application response.")
    user_id: str = Field(description="User who must approve or revoke this consent.")
    client_id: str = Field(description="OAuth client requesting access. In this demo it is always `bank_d`.")
    requested_banks: list[BankId] = Field(description="Banks the user is authorizing Bank D to contact.")
    scopes: list[str] = Field(description="Data categories the user is authorizing Bank D to access.")
    status: ConsentStatus = Field(description="Consent state. Token exchange only works after status is `approved`.")
    created_at: datetime = Field(description="When the consent request was created.")
    expires_at: datetime = Field(description="When the consent grant expires.")
    approved_at: datetime | None = Field(default=None, description="When the user approved the consent.")
    authorization_code: str | None = Field(
        default=None,
        description="Short-lived code generated after approval. Copy this into `/oauth/token` as `code`.",
    )
    code_expires_at: datetime | None = Field(default=None, description="When the authorization code expires.")


class ConsentApproval(BaseModel):
    user_id: str = Field(
        examples=["user_123"],
        description="Must match the consent owner's `user_id`. Use `user_123` for the demo.",
    )
    approve: bool = Field(
        default=True,
        description="Use `true` to approve consent and generate an authorization code. Use `false` to deny.",
    )


class TokenRequest(BaseModel):
    grant_type: str = Field(
        default="authorization_code",
        description="OAuth grant type. Keep this as `authorization_code`.",
    )
    code: str = Field(
        examples=["code_copy_from_consent_approval_response"],
        description="Copy `authorization_code` from the approved consent response.",
    )
    client_id: str = Field(
        default="bank_d",
        description="Bank D OAuth client id. Use `bank_d` in this demo.",
    )
    client_secret: str = Field(
        default="bank-d-client-secret",
        description="Bank D OAuth client secret for this demo.",
    )


class TokenResponse(BaseModel):
    access_token: str = Field(description="Bearer token. Paste this into Swagger `Authorize` for protected endpoints.")
    token_type: str = Field(default="Bearer", description="Token type used in the Authorization header.")
    expires_in: int = Field(description="Token lifetime in seconds.")
    scope: str = Field(description="Scopes included in the token.")


class BankDataResponse(BaseModel):
    bank_id: BankId
    user_id: str
    balances: dict[str, float] | None = None
    transactions: list[dict[str, Any]] | None = None
    credit_behavior: dict[str, Any] | None = None


class ConsentVerificationResult(BaseModel):
    bank_id: BankId = Field(description="Bank that verified the consent token.")
    consent_id: str = Field(description="Consent id found in the OAuth access token.")
    user_id: str = Field(description="User id found in the token subject.")
    client_id: str = Field(description="OAuth client id found in the token. Must be `bank_d`.")
    verified: bool = Field(description="True only when token signature, consent status, bank, user, and scopes are valid.")
    checks: dict[str, bool] = Field(description="Individual checks performed by the bank resource server.")
    authorized_scopes: list[str] = Field(description="Scopes this bank is allowed to return for this token.")
    explanation: str = Field(description="Plain-English summary of the verification result.")


class LoanDecision(BaseModel):
    application_id: str = Field(description="Loan application id that was decided.")
    status: LoanStatus
    reason: str
    collected_banks: list[BankId]


class FullWorkflowResult(BaseModel):
    step_1_loan_application: LoanApplication
    step_2_user_consent: ConsentRequest
    step_3_bank_d_token: TokenResponse
    step_4_banks_verify_consent: list[ConsentVerificationResult]
    step_5_collected_financial_data: LoanApplication
    step_6_loan_decision: LoanDecision
