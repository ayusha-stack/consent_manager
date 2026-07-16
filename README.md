# Secure Open-Banking Loan Approval

This is a runnable FastAPI reference project for a loan application at Bank D where the customer holds accounts at Banks A, B, and C. It models a unified consent layer, OAuth2-style authorization-code exchange, signed bearer tokens, bank resource APIs, and a simple loan decision engine.

## Architecture

```mermaid
sequenceDiagram
    participant U as User
    participant D as Bank D Loan App
    participant C as Unified Consent Server
    participant A as Banks A-C Resource APIs

    U->>D: Apply for loan
    D->>C: Create consent request for banks/scopes
    C->>U: Show requested data sharing details
    U->>C: Approve consent
    C->>D: Authorization code
    D->>C: Exchange code using Bank D client credentials
    C->>D: Access token scoped to user, banks, consent, scopes
    D->>A: Request balances/transactions/credit behavior with token
    A->>A: Verify issuer, signature, client_id, subject, consent, scopes
    A->>D: Return authorized financial data
    D->>D: Run loan policy and record decision
```

## Security Model

- User consent is explicit: `POST /consents/{id}/approve` issues an authorization code only after the matching user approves.
- Bank D is authenticated as an OAuth client at `POST /oauth/token` using `client_id` and `client_secret`.
- Bank D never receives or uses the user's bank credentials.
- Banks A-C validate a signed access token before returning data.
- Tokens include `sub` for the user, `client_id` for Bank D, `consent_id`, `scope`, allowed `banks`, issuer, issued-at, and expiry.
- Consent revocation marks related tokens inactive via `POST /consents/{id}/revoke`.

For production, replace the demo HS256 token and in-memory store with a real authorization server, asymmetric JWT signing, mTLS or private_key_jwt client authentication, persistent consent records, audit logs, replay protection, and regulatory-grade customer authentication.

## Standards and Platform Options

- OAuth 2.0 Authorization Code with PKCE and the OAuth 2.0 Security Best Current Practice: [RFC 9700](https://www.rfc-editor.org/rfc/rfc9700).
- OpenID Connect and Financial-grade API security profiles for high-value financial APIs: [OpenID FAPI 2.0 Security Profile](https://openid.net/specs/fapi-security-profile-2_0.html).
- UK-style open banking account information APIs: [Open Banking UK Read/Write API Specifications](https://openbankinguk.github.io/knowledge-base-pub/standards/read-write.html).
- US open finance data model/API direction: [Financial Data Exchange](https://financialdataexchange.org/).
- Unified consent or national data-sharing models can be implemented through an aggregator or exchange layer similar in concept to SGFinDex, Plaid, Tink, TrueLayer, Yapily, Akoya, or a bank consortium gateway.

## Run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open:

- API docs: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

## Demo Workflow

In another terminal:

```bash
bash scripts/demo_flow.sh
```

The script performs:

1. Bank D creates a loan application and consent request.
2. The user approves consent.
3. Bank D exchanges the authorization code for a delegated token.
4. Bank D collects data from Banks A-C.
5. Bank D generates a decision.

## Key Endpoints

- `POST /loan-applications` creates a Bank D loan application and consent request.
- `GET /consents/{consent_id}` displays requested banks and scopes.
- `POST /consents/{consent_id}/approve` simulates explicit user approval or denial.
- `POST /oauth/token` exchanges the authorization code for a bearer token.
- `GET /banks/{bank_id}/users/{user_id}/financial-data` represents a resource server endpoint at Bank A, B, or C.
- `POST /bank-d/loan-applications/{id}/collect-data` collects authorized financial data.
- `POST /bank-d/loan-applications/{id}/decision` runs the loan decision policy.
- `POST /consents/{consent_id}/revoke` revokes consent and invalidates issued tokens.

## Token and Consent Lifecycle

1. `pending`: Bank D asks for specific data scopes from selected banks.
2. `approved`: The user approves; the consent server issues a short-lived authorization code.
3. `token issued`: Bank D exchanges the code with client authentication. The code is single-use.
4. `bank verification`: Banks A-C do not approve consent. They verify the OAuth token against the approved consent before returning data.
5. `active access`: Bank D calls Banks A-C. Each bank checks token signature, user subject, Bank D client identity, bank audience, scopes, and consent status.
6. `expired/revoked`: Tokens expire quickly. If the user revokes consent, existing tokens are marked inactive.

## Bank-Side Consent Verification

Use `GET /banks/{bank_id}/consents/verify` after `POST /oauth/token`.

Each bank verifies:

- The token has a `consent_id`.
- The consent exists and is `approved`.
- The token subject matches the requested `user_id`.
- The token was issued to Bank D using `client_id=bank_d`.
- The bank is included in the consent.
- The token scopes are included in the approved consent.

Only after those checks pass does `GET /banks/{bank_id}/users/{user_id}/financial-data` return data.

## Test

```bash
pytest
```
