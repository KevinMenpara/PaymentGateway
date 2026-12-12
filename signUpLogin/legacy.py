"""Verify passwords stored by the original version of the app.

Early accounts stored passwords AES-ECB encrypted (twice) with ENCRYPTION_KEY
instead of hashing them. On a successful login, the password is re-saved as a
proper hash (see User.check_password), after which this module is no longer
used for that account. Without ENCRYPTION_KEY, legacy passwords can't be
verified and those users need to sign up again.
"""
import base64

from django.conf import settings


def _cipher():
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = base64.b64decode(settings.ENCRYPTION_KEY)
    return Cipher(algorithms.AES(key), modes.ECB(), backend=default_backend())


def _encrypt(plaintext):
    data = plaintext.encode()
    pad = 16 - (len(data) % 16)
    data += bytes([pad] * pad)
    encryptor = _cipher().encryptor()
    return base64.b64encode(encryptor.update(data) + encryptor.finalize()).decode()


def _decrypt(ciphertext):
    decryptor = _cipher().decryptor()
    data = decryptor.update(base64.b64decode(ciphertext)) + decryptor.finalize()
    return data[: -data[-1]].decode()


def legacy_password_matches(raw_password, stored):
    """True if `stored` is a legacy double-encrypted form of `raw_password`."""
    if not getattr(settings, "ENCRYPTION_KEY", ""):
        return False
    try:
        return _decrypt(stored) == _encrypt(raw_password)
    except Exception:
        return False
