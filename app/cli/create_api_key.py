"""CLI для генерации hash record API key."""

import argparse
from uuid import UUID

from app.core.auth import hash_api_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Сгенерировать API key record для settings.")
    parser.add_argument("--key-id", required=True)
    parser.add_argument("--owner-id", required=True)
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--scopes", required=True)
    args = parser.parse_args()

    owner_id = UUID(args.owner_id)
    key_hash = hash_api_key(args.api_key)
    print(f"{args.key_id}:{owner_id}:{key_hash}:{args.scopes}")


if __name__ == "__main__":
    main()
