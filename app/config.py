from pydantic import BaseModel


class Settings(BaseModel):
    issuer: str = "https://consent.example.local"
    jwt_secret: str = "dev-only-change-me-with-at-least-32-bytes"
    jwt_algorithm: str = "HS256"
    access_token_ttl_seconds: int = 900
    auth_code_ttl_seconds: int = 300
    bank_d_api_key: str = "bank-d-service-key"


settings = Settings()
