"""API key authentication primitives.

Plaintext API keys не хранятся в settings и не пишутся в events. Runtime
сравнивает только SHA-256 hash переданного ключа с hash records из конфигурации.
"""

import hashlib
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class ApiPrincipal:
    key_id: str
    owner_id: UUID
    scopes: frozenset[str]


class ApiKeyStore:
    def __init__(self, principals_by_hash: dict[str, ApiPrincipal]) -> None:
        self._principals_by_hash = principals_by_hash

    @classmethod
    def from_records(cls, records: str) -> "ApiKeyStore":
        principals: dict[str, ApiPrincipal] = {}
        for raw_record in records.split(";"):
            if not raw_record.strip():
                continue
            key_id, owner_id, key_hash, scopes = raw_record.split(":", 3)
            principals[key_hash] = ApiPrincipal(
                key_id=key_id,
                owner_id=UUID(owner_id),
                scopes=frozenset(scope.strip() for scope in scopes.split(",") if scope.strip()),
            )
        return cls(principals)

    @classmethod
    def from_plaintext(
        cls, *, key_id: str, owner_id: UUID, key: str, scopes: set[str]
    ) -> "ApiKeyStore":
        return cls({hash_api_key(key): ApiPrincipal(key_id, owner_id, frozenset(scopes))})

    def authenticate(self, api_key: str) -> ApiPrincipal | None:
        return self._principals_by_hash.get(hash_api_key(api_key))


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()
