import hashlib
import hmac
import secrets


def generate_api_key(tenant_slug: str) -> str:
    """
    Generate a tenant-specific API key.
    """

    secret = secrets.token_urlsafe(32)

    return f"{tenant_slug}.{secret}"


def hash_api_key(api_key: str) -> str:
    """
    Generate SHA-256 hash of an API key.
    """

    return hashlib.sha256(
        api_key.encode("utf-8")
    ).hexdigest()


def verify_api_key(
    provided_key: str,
    stored_hash: str
) -> bool:
    """
    Verify an API key against its stored hash.
    """

    provided_hash = hash_api_key(provided_key)

    return hmac.compare_digest(
        provided_hash,
        stored_hash
    )