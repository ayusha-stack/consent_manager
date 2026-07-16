from datetime import timedelta
from typing import Any

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.models import BankId, ConsentStatus, ConsentVerificationResult
from app.store import CLIENTS, consents, issued_tokens, utcnow

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Paste only the `access_token` returned by `/oauth/token`. Swagger will send it as `Authorization: Bearer <token>`.",
)


def authenticate_client(client_id: str, client_secret: str) -> None:
    client = CLIENTS.get(client_id)
    if not client or client["secret"] != client_secret:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OAuth client credentials")


def issue_access_token(consent_id: str) -> str:
    consent = consents[consent_id]
    expires_at = utcnow() + timedelta(seconds=settings.access_token_ttl_seconds)
    payload = {
        "iss": settings.issuer,
        "sub": consent.user_id,
        "client_id": consent.client_id,
        "consent_id": consent.id,
        "scope": " ".join(consent.scopes),
        "banks": [bank.value for bank in consent.requested_banks],
        "iat": int(utcnow().timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    issued_tokens[token] = {"active": True, "consent_id": consent.id, "expires_at": expires_at}
    return token


def decode_access_token(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> dict[str, Any]:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    token = credentials.credentials
    if not issued_tokens.get(token, {}).get("active"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token is unknown or revoked")
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.issuer,
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token") from exc


def require_bank_d_service(
    x_bank_d_api_key: str | None = Header(
        default=None,
        description="Demo Bank D service API key. Use `bank-d-service-key`.",
        examples=["bank-d-service-key"],
    )
) -> None:
    if x_bank_d_api_key != settings.bank_d_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Bank D service key")


def require_bank_scope(token: dict[str, Any], bank_id: BankId, user_id: str, required_scope: str) -> None:
    consent = consents.get(token.get("consent_id"))
    if not consent or consent.status != ConsentStatus.approved:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Consent is not active")
    if token.get("sub") != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token subject does not match user")
    if token.get("client_id") != "bank_d":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token was not issued to Bank D")
    if bank_id.value not in token.get("banks", []):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token is not valid for this bank")
    if required_scope not in token.get("scope", "").split():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Missing scope: {required_scope}")


def verify_consent_for_bank(token: dict[str, Any], bank_id: BankId, user_id: str) -> ConsentVerificationResult:
    consent = consents.get(token.get("consent_id"))
    token_scopes = token.get("scope", "").split()
    checks = {
        "token_has_consent_id": bool(token.get("consent_id")),
        "consent_exists": consent is not None,
        "consent_is_approved": bool(consent and consent.status == ConsentStatus.approved),
        "token_subject_matches_user": token.get("sub") == user_id,
        "token_client_is_bank_d": token.get("client_id") == "bank_d",
        "bank_is_in_user_consent": bank_id.value in token.get("banks", []),
        "token_has_at_least_one_scope": bool(token_scopes),
        "token_scopes_match_consent": bool(consent and set(token_scopes).issubset(set(consent.scopes))),
    }
    verified = all(checks.values())
    result = ConsentVerificationResult(
        bank_id=bank_id,
        consent_id=token.get("consent_id", ""),
        user_id=token.get("sub", ""),
        client_id=token.get("client_id", ""),
        verified=verified,
        checks=checks,
        authorized_scopes=token_scopes if verified else [],
        explanation=(
            f"{bank_id.value} accepts this OAuth token: user consent is approved and Bank D is authorized."
            if verified
            else f"{bank_id.value} rejects this OAuth token because one or more consent checks failed."
        ),
    )
    if not verified:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=result.model_dump(mode="json"))
    return result
