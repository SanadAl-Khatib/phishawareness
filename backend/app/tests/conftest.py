"""Shared test setup, loaded before the test modules (so before the settings
object is built).

Tokens in tests are signed with a key of at least 32 bytes: the development
default is shorter than RFC 7518 recommends for HS256 and PyJWT warns about
it on every token. Production refuses the default key outright (main.py).
"""
import os

os.environ.setdefault("SECRET_KEY", "test-only-jwt-signing-key-0123456789abcdef")
# Tests never reach the internet: the password policy checks the bundled
# list only; test_passwords.py fakes Have I Been Pwned at the network call.
os.environ.setdefault("PASSWORD_BREACH_CHECK", "local")
