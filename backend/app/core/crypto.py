# In simple words: Encrypts and decrypts the tokens. In the cloud we use Google Cloud KMS, and the main key
# never leaves KMS. For local work we use AES-256.

"""Encryption of per-user credentials (OAuth tokens, IMAP app passwords).

Production: Cloud KMS symmetric key (keys never leave KMS; IAM-controlled; audit-logged).
Local/tests: AES-256-GCM with a key derived from LOCAL_ENCRYPTION_KEY.
"""

import hashlib
import os
from typing import Protocol

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Crypto(Protocol):
    async def encrypt(self, plaintext: bytes) -> bytes: ...
    async def decrypt(self, ciphertext: bytes) -> bytes: ...


class KmsCrypto:
    def __init__(self, key_name: str) -> None:
        if not key_name:
            raise ValueError("KMS_KEY_NAME is required outside LOCAL_MODE")
        self._key = key_name
        self._client = None  # created lazily inside the running event loop (grpc.aio)

    def _c(self):
        if self._client is None:
            from google.cloud import kms

            self._client = kms.KeyManagementServiceAsyncClient()
        return self._client

    async def encrypt(self, plaintext: bytes) -> bytes:
        resp = await self._c().encrypt(request={"name": self._key, "plaintext": plaintext})
        return resp.ciphertext

    async def decrypt(self, ciphertext: bytes) -> bytes:
        resp = await self._c().decrypt(request={"name": self._key, "ciphertext": ciphertext})
        return resp.plaintext


class LocalCrypto:
    def __init__(self, secret: str) -> None:
        self._aes = AESGCM(hashlib.sha256(secret.encode()).digest())

    async def encrypt(self, plaintext: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, plaintext, None)

    async def decrypt(self, ciphertext: bytes) -> bytes:
        return self._aes.decrypt(ciphertext[:12], ciphertext[12:], None)
