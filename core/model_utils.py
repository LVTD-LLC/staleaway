import random
import secrets
import string


def generate_random_key():
    characters = string.ascii_letters + string.digits
    return "".join(random.choice(characters) for _ in range(30))


def generate_invite_token():
    return secrets.token_urlsafe(32)
