"""
OTP service for resident registration phone verification.

- Generates 6-digit OTPs
- Stores ONLY a SHA-256 HMAC hash of the OTP in memory (never plain text, never in DB)
- OTP expires after 2 minutes (OTP_TTL_SECONDS)
- Resend cooldown of 30 seconds per phone number (RESEND_COOLDOWN_SECONDS)
- Limited verification attempts per OTP (MAX_ATTEMPTS)
"""
import hashlib
import hmac
import os
import secrets
import time

OTP_TTL_SECONDS = 120          # 2 minutes
RESEND_COOLDOWN_SECONDS = 30   # 30 seconds
MAX_ATTEMPTS = 5

# In-memory store: phone -> {"otp_hash", "expires_at", "last_sent", "attempts"}
_otp_store = {}


def _secret() -> str:
    return os.getenv('SECRET_KEY', 'civicfix_otp_secret')


def _hash_otp(phone: str, otp: str) -> str:
    return hmac.new(
        _secret().encode(),
        f"{phone}:{otp}".encode(),
        hashlib.sha256,
    ).hexdigest()


def send_otp(phone: str):
    """
    Generates and stores a new OTP for the phone number.
    Returns (otp_plain_text_or_None, error_message_or_None, cooldown_remaining_seconds).
    The plain OTP is returned ONLY so the caller can log it in development;
    it is never persisted.
    """
    now = time.time()
    entry = _otp_store.get(phone)

    if entry and now - entry['last_sent'] < RESEND_COOLDOWN_SECONDS:
        remaining = int(RESEND_COOLDOWN_SECONDS - (now - entry['last_sent'])) + 1
        return None, f"Please wait {remaining}s before requesting a new OTP.", remaining

    otp = f"{secrets.randbelow(1000000):06d}"
    _otp_store[phone] = {
        'otp_hash': _hash_otp(phone, otp),
        'expires_at': now + OTP_TTL_SECONDS,
        'last_sent': now,
        'attempts': 0,
    }
    return otp, None, 0


def verify_otp(phone: str, code: str):
    """
    Verifies the OTP. Returns (success: bool, message: str).
    On success the OTP entry is destroyed (single-use).
    """
    entry = _otp_store.get(phone)
    if not entry:
        return False, "No OTP was requested for this number. Please request a new OTP."

    now = time.time()
    if now > entry['expires_at']:
        _otp_store.pop(phone, None)
        return False, "OTP has expired (valid for 2 minutes). Please request a new OTP."

    if entry['attempts'] >= MAX_ATTEMPTS:
        _otp_store.pop(phone, None)
        return False, "Too many incorrect attempts. Please request a new OTP."

    entry['attempts'] += 1
    candidate = (code or '').strip()

    if hmac.compare_digest(entry['otp_hash'], _hash_otp(phone, candidate)):
        _otp_store.pop(phone, None)
        return True, "Phone number verified successfully."

    remaining_attempts = MAX_ATTEMPTS - entry['attempts']
    return False, f"Incorrect OTP. {remaining_attempts} attempt(s) remaining."


def is_verified_session(phone: str, session_verified_phone) -> bool:
    """Checks that the session holds a verified flag for this exact phone."""
    return bool(session_verified_phone) and session_verified_phone == phone
