import hashlib
import json
from dataclasses import dataclass
from uuid import UUID

import bcrypt
import pyseto
from pyseto import Key

from obligation_graph.domain.errors import DomainError
from obligation_graph.domain.lifecycle import Role


class AuthError(DomainError):
    code = "unauthorized"
    status = 401


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    tenant_id: UUID
    role: Role


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


class TokenService:
    def __init__(self, secret: str, access_ttl_minutes: int, refresh_ttl_days: int) -> None:
        self._key = Key.new(version=4, purpose="local", key=hashlib.sha256(secret.encode()).digest())
        self._ttl = {"access": access_ttl_minutes * 60, "refresh": refresh_ttl_days * 86400}

    def issue(self, principal: Principal, kind: str) -> str:
        payload = {
            "sub": str(principal.user_id),
            "tid": str(principal.tenant_id),
            "role": principal.role.value,
            "typ": kind,
        }
        token = pyseto.encode(self._key, payload, serializer=json, exp=self._ttl[kind])
        return token.decode()

    def verify(self, token: str, kind: str) -> Principal:
        try:
            decoded = pyseto.decode(self._key, token, deserializer=json)
        except (pyseto.DecryptError, pyseto.VerifyError, ValueError) as exc:
            raise AuthError("недействительный токен") from exc
        payload = decoded.payload
        if not isinstance(payload, dict) or payload.get("typ") != kind:
            raise AuthError("неверный тип токена")
        return Principal(UUID(payload["sub"]), UUID(payload["tid"]), Role(payload["role"]))
