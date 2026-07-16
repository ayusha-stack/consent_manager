#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
PYTHON="${PYTHON:-python3}"

echo "1. Bank D creates a loan application and unified consent request"
APP_JSON=$(curl -sS -X POST "$BASE_URL/loan-applications" \
  -H "Content-Type: application/json" \
  -d '{"user_id":"user_123","amount":25000,"requested_banks":["bank_a","bank_b","bank_c"],"requested_scopes":["balances","transactions","credit_behavior"]}')
echo "$APP_JSON"

APP_ID=$("$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["id"])' <<< "$APP_JSON")
CONSENT_ID=$("$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["consent_id"])' <<< "$APP_JSON")

echo
echo "2. User approves the consent request"
CONSENT_JSON=$(curl -sS -X POST "$BASE_URL/consents/$CONSENT_ID/approve" \
  -H "Content-Type: application/json" \
  -d '{"user_id":"user_123","approve":true}')
echo "$CONSENT_JSON"

CODE=$("$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["authorization_code"])' <<< "$CONSENT_JSON")

echo
echo "3. Bank D exchanges the authorization code for a delegated access token"
TOKEN_JSON=$(curl -sS -X POST "$BASE_URL/oauth/token" \
  -H "Content-Type: application/json" \
  -d "{\"grant_type\":\"authorization_code\",\"code\":\"$CODE\",\"client_id\":\"bank_d\",\"client_secret\":\"bank-d-client-secret\"}")
echo "$TOKEN_JSON"

ACCESS_TOKEN=$("$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["access_token"])' <<< "$TOKEN_JSON")

echo
echo "4. Bank D collects user-authorized data from Banks A-C"
curl -sS -X POST "$BASE_URL/bank-d/loan-applications/$APP_ID/collect-data" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "X-Bank-D-API-Key: bank-d-service-key"

echo
echo
echo "5. Bank D makes a loan decision"
curl -sS -X POST "$BASE_URL/bank-d/loan-applications/$APP_ID/decision" \
  -H "X-Bank-D-API-Key: bank-d-service-key"
echo
