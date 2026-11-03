"""
Encrypted backup copies (D32), for folders that leave the shop: Google Drive,
OneDrive, a USB drive.

AES-256-GCM in 1 MiB chunks, so a file of any size is encrypted without
loading it whole, and a changed, cut-off or re-ordered file is refused instead
of restored. The key is the shop's recovery key: 32 letters and digits, printed
on the recovery sheet. Without it an encrypted copy cannot be read by anyone,
this system included.

File layout:
    MAGIC | key id (8 bytes) | salt (16 bytes) | chunks
    chunk = ciphertext length (4 bytes, big-endian) + ciphertext with tag
Each file gets its own key (HKDF of the recovery key and the salt); a chunk's
nonce is its number plus a last-chunk flag, and the header is authenticated
with every chunk.
"""

import base64
import binascii
import hashlib
import os
import secrets
import struct
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b"RMS-BACKUP-1\n"
HEADER_SIZE = len(MAGIC) + 8 + 16
CHUNK = 1024 * 1024
KEY_BYTES = 20  # 160 bits: 32 base32 characters
ENCRYPTED_SUFFIX = ".enc"


class BackupKeyError(Exception):
    """The recovery key is mistyped or belongs to another shop."""


class BackupFileError(Exception):
    """The file is not an encrypted backup, or it is damaged or incomplete."""


def new_recovery_key() -> str:
    """A fresh key, as printed on the recovery sheet: ABCD-EFGH-... (8 groups of 4)."""
    text = base64.b32encode(secrets.token_bytes(KEY_BYTES)).decode()
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def parse_recovery_key(text: str) -> bytes:
    """Accepts the key as typed: any case, with or without dashes and spaces; 0 and 1 read as O and I."""
    clean = "".join(c for c in text.upper() if c.isalnum()).replace("0", "O").replace("1", "I")
    if len(clean) != 32:
        raise BackupKeyError("A recovery key has 32 letters and digits (8 groups of 4).")
    try:
        return base64.b32decode(clean)
    except binascii.Error:
        raise BackupKeyError("That is not a recovery key; check it against the recovery sheet.") from None


def read_key_file(path: Path) -> bytes:
    try:
        return parse_recovery_key(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise BackupKeyError("No recovery key has been made on this computer yet.") from None


def key_id(key: bytes) -> bytes:
    """Stored in each file, so a wrong key is reported as such, not as a damaged file."""
    return hashlib.sha256(b"rms-backup-key-id" + key).digest()[:8]


def _file_cipher(key: bytes, salt: bytes) -> AESGCM:
    return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"rms-backup-file").derive(key))


def _nonce(number: int, last: bool) -> bytes:
    return struct.pack(">QI", number, 1 if last else 0)


def encrypt_file(source: Path, target: Path, key: bytes) -> None:
    salt = os.urandom(16)
    header = MAGIC + key_id(key) + salt
    cipher = _file_cipher(key, salt)
    with open(source, "rb") as fin, open(target, "wb") as fout:
        fout.write(header)
        number, chunk = 0, fin.read(CHUNK)
        while True:
            following = fin.read(CHUNK)
            last = not following
            sealed = cipher.encrypt(_nonce(number, last), chunk, header)
            fout.write(struct.pack(">I", len(sealed)) + sealed)
            if last:
                return
            number, chunk = number + 1, following


def decrypt_file(source: Path, target: Path, key: bytes) -> None:
    with open(source, "rb") as fin:
        header = fin.read(HEADER_SIZE)
        if len(header) < HEADER_SIZE or not header.startswith(MAGIC):
            raise BackupFileError("This is not an encrypted backup of this system.")
        if header[len(MAGIC):len(MAGIC) + 8] != key_id(key):
            raise BackupKeyError("This backup was encrypted with a different recovery key.")
        cipher = _file_cipher(key, header[-16:])
        with open(target, "wb") as fout:
            number, size = 0, fin.read(4)
            while True:
                if len(size) < 4:
                    raise BackupFileError("The encrypted backup is incomplete (the file was cut off).")
                length = struct.unpack(">I", size)[0]
                sealed = fin.read(length)
                if length > CHUNK + 16 or len(sealed) < length:
                    raise BackupFileError("The encrypted backup is damaged or incomplete.")
                size = fin.read(4)
                last = not size
                try:
                    fout.write(cipher.decrypt(_nonce(number, last), sealed, header))
                except InvalidTag:
                    raise BackupFileError("The encrypted backup is damaged or incomplete.") from None
                if last:
                    return
                number += 1
