"""Security helpers: Argon2id passwords, JWT tokens, Fernet API keys, SSRF & upload guards."""

from __future__ import annotations

import io
import ipaddress
import re
import socket
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import docx
import jwt
import pymupdf
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status

from app.core.config import get_web_settings

_password_hasher = PasswordHasher()

_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(all\s+)?(previous|system)\s+prompt"),
    re.compile(r"(?i)you\s+are\s+now\s+(a|an|in)\s+"),
    re.compile(r"(?i)system\s*:\s*"),
    re.compile(r"(?i)execute\s+(shell|bash|powershell|cmd|command)"),
]

_SAFE_SCHEMES = {"http", "https"}
_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}
_BLOCKED_SUFFIXES = (".local", ".internal", ".localhost")


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    if not password or not password_hash:
        return False
    try:
        return bool(_password_hasher.verify(password_hash, password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    user_id: str,
    expires_minutes: int | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> tuple[str, str, datetime]:
    """Create a signed HS256 JWT token with `sub`, `jti`, `iat`, `exp`.

    Returns `(encoded_token, jti, expires_at_utc)`.
    """
    settings = get_web_settings()
    ttl_minutes = expires_minutes if expires_minutes is not None else settings.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl_minutes)
    jti = uuid.uuid4().hex
    payload: dict[str, Any] = {
        "sub": user_id,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, jti, expires_at


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an HS256 JWT token."""
    settings = get_web_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "jti", "exp"]},
        )
        return payload
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": "Invalid or expired authentication token."},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def _get_fernet() -> Fernet:
    settings = get_web_settings()
    return Fernet(settings.encryption_key.strip().encode("ascii"))


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a user-supplied secret (e.g., LLM API key) at rest via Fernet."""
    cleaned = (plaintext or "").strip()
    if not cleaned:
        raise ValueError("Cannot encrypt an empty secret.")
    return _get_fernet().encrypt(cleaned.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a Fernet-encrypted secret in memory."""
    if not ciphertext:
        raise ValueError("Empty ciphertext.")
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored secret with current ENCRYPTION_KEY.") from exc


def mask_api_key(plaintext: str) -> str:
    """Return a non-sensitive masked hint for display (e.g., `...7a9f`)."""
    cleaned = (plaintext or "").strip()
    if len(cleaned) <= 4:
        return "****"
    return f"...{cleaned[-4:]}"


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def is_safe_http_url(url: str, resolve_dns: bool = False) -> bool:
    """Hardened SSRF guard allowing only public HTTP/HTTPS URLs.

    Blocks non-HTTP(S) schemes, embedded credentials, `.local`/`.internal` hostnames,
    loopback, RFC1918 (`10/8`, `172.16/12`, `192.168/16`), link-local (`169.254/16`),
    and IPv6 loopback/ULA/link-local addresses.
    """
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False

    if parsed.scheme.lower() not in _SAFE_SCHEMES:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES:
        return False
    if any(host.endswith(suffix) for suffix in _BLOCKED_SUFFIXES):
        return False

    # Check IP literals directly (including IPv4/IPv6)
    try:
        ip_obj = ipaddress.ip_address(host)
        return not _is_disallowed_ip(ip_obj)
    except ValueError:
        pass

    # Require a dotted public hostname
    if "." not in host:
        return False

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            for info in infos:
                addr = info[4][0].split("%")[0]
                ip_obj = ipaddress.ip_address(addr)
                if _is_disallowed_ip(ip_obj):
                    return False
        except OSError:
            return False

    return True


def sanitize_untrusted_text(text: str, max_length: int = 12000) -> str:
    """Sanitize untrusted text against control characters and prompt-injection directives."""
    if not text:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    for pattern in _PROMPT_INJECTION_PATTERNS:
        cleaned = pattern.sub("[REMOVED_UNTRUSTED_DIRECTIVE]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length] + "..."
    return cleaned


def sanitize_filename(filename: str) -> str:
    """Strip path components and unsafe characters from a user-supplied filename."""
    base = Path(filename or "resume").name
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip()
    return cleaned[:200] or "resume"


def validate_upload_bytes(
    filename: str,
    content: bytes,
    max_bytes: int | None = None,
    max_docx_uncompressed: int | None = None,
) -> tuple[str, str]:
    """Validate uploaded resume filename, size, magic bytes, and structural integrity.

    Returns `(safe_filename, file_type)` where `file_type` is `'pdf'` or `'docx'`.
    Raises HTTPException(400/413) on violation.
    """
    settings = get_web_settings()
    byte_limit = max_bytes if max_bytes is not None else settings.max_upload_bytes
    docx_limit = (
        max_docx_uncompressed
        if max_docx_uncompressed is not None
        else settings.max_docx_uncompressed_bytes
    )

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in {".pdf", ".docx"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FILE_TYPE",
                "message": "Only .pdf and .docx resume files are supported.",
            },
        )

    if len(content) > byte_limit:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail={
                "code": "FILE_TOO_LARGE",
                "message": f"Uploaded file exceeds maximum allowed size ({byte_limit} bytes).",
            },
        )

    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "EMPTY_FILE", "message": "Uploaded file is empty."},
        )

    if ext == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "INVALID_PDF",
                    "message": "File does not have a valid PDF header.",
                },
            )
        try:
            with pymupdf.open(stream=content, filetype="pdf") as pdf_doc:
                if pdf_doc.is_encrypted or pdf_doc.needs_pass:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail={
                            "code": "ENCRYPTED_PDF",
                            "message": "Password-protected or encrypted PDFs are not supported.",
                        },
                    )
                if pdf_doc.page_count < 1:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail={"code": "INVALID_PDF", "message": "PDF contains no pages."},
                    )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "CORRUPT_PDF", "message": "Uploaded PDF is corrupt or unreadable."},
            ) from exc
        return safe_name, "pdf"

    # DOCX validation: ZIP magic bytes + Content_Types + zip-bomb protection + python-docx parse
    if not content.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_DOCX",
                "message": "File does not have a valid DOCX archive signature.",
            },
        )
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = zf.namelist()
            if "[Content_Types].xml" not in names:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "code": "INVALID_DOCX",
                        "message": "DOCX archive is missing [Content_Types].xml.",
                    },
                )
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > docx_limit:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "code": "DOCX_ZIP_BOMB",
                        "message": "DOCX uncompressed content exceeds safety limit.",
                    },
                )
        docx.Document(io.BytesIO(content))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "CORRUPT_DOCX", "message": "Uploaded DOCX is corrupt or unreadable."},
        ) from exc

    return safe_name, "docx"
