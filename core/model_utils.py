import random
import secrets
import string


def generate_random_key():
    characters = string.ascii_letters + string.digits
    return "".join(random.choice(characters) for _ in range(30))


def generate_invite_token():
    return secrets.token_urlsafe(32)


API_TOKEN_PREFIX = "sa_"


def generate_api_token():
    return API_TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_api_token(token: str) -> str:
    import hashlib

    return hashlib.sha256(token.encode()).hexdigest()


def generate_oauth_client_id():
    return "sac_" + secrets.token_urlsafe(18)
