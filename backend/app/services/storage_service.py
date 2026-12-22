import hashlib
import hmac
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import httpx

from app.config import get_settings


class StorageService:
    """Private file storage supporting Supabase Storage (production) and signed local storage (dev/test)."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.local_root = Path(self.settings.LOCAL_STORAGE_DIR).resolve()
        self.local_root.mkdir(parents=True, exist_ok=True)

    def upload_bytes(self, storage_path: str, data: bytes, content_type: str = "application/pdf") -> str:
        clean_path = storage_path.lstrip("/")
        if self.settings.is_supabase_storage_configured:
            url = (
                f"{self.settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/"
                f"{self.settings.SUPABASE_STORAGE_BUCKET}/{clean_path}"
            )
            headers = {
                "Authorization": f"Bearer {self.settings.SUPABASE_SERVICE_ROLE_KEY}",
                "apikey": self.settings.SUPABASE_SERVICE_ROLE_KEY,
                "Content-Type": content_type,
                "x-upsert": "true",
            }
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, content=data, headers=headers)
                resp.raise_for_status()
            return clean_path

        target = (self.local_root / clean_path).resolve()
        if not str(target).startswith(str(self.local_root)):
            raise ValueError("Invalid storage path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return clean_path

    def download_bytes(self, storage_path: str) -> bytes:
        clean_path = storage_path.lstrip("/")
        if self.settings.is_supabase_storage_configured:
            url = (
                f"{self.settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/"
                f"{self.settings.SUPABASE_STORAGE_BUCKET}/{clean_path}"
            )
            headers = {
                "Authorization": f"Bearer {self.settings.SUPABASE_SERVICE_ROLE_KEY}",
                "apikey": self.settings.SUPABASE_SERVICE_ROLE_KEY,
            }
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url, headers=headers)
                resp.raise_for_status()
                return resp.content

        target = (self.local_root / clean_path).resolve()
        if not str(target).startswith(str(self.local_root)) or not target.exists():
            raise FileNotFoundError(f"Stored file not found: {clean_path}")
        return target.read_bytes()

    def create_signed_url(self, storage_path: str, expires_in: int = 120, base_api_url: str = "") -> str:
        clean_path = storage_path.lstrip("/")
        if self.settings.is_supabase_storage_configured:
            url = (
                f"{self.settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/sign/"
                f"{self.settings.SUPABASE_STORAGE_BUCKET}/{clean_path}"
            )
            headers = {
                "Authorization": f"Bearer {self.settings.SUPABASE_SERVICE_ROLE_KEY}",
                "apikey": self.settings.SUPABASE_SERVICE_ROLE_KEY,
                "Content-Type": "application/json",
            }
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(url, json={"expiresIn": expires_in}, headers=headers)
                resp.raise_for_status()
                signed_rel = resp.json().get("signedURL", "")
                if signed_rel.startswith("http"):
                    return signed_rel
                return f"{self.settings.SUPABASE_URL.rstrip('/')}/storage/v1{signed_rel}"

        exp = int(time.time()) + expires_in
        sig = self._sign_local_path(clean_path, exp)
        qs = urlencode({"path": clean_path, "exp": exp, "sig": sig})
        prefix = base_api_url.rstrip("/")
        return f"{prefix}/api/v1/storage/signed?{qs}"

    def verify_local_signature(self, storage_path: str, exp: int, sig: str) -> bool:
        if int(time.time()) > exp:
            return False
        expected = self._sign_local_path(storage_path.lstrip("/"), exp)
        return hmac.compare_digest(expected, sig)

    def _sign_local_path(self, clean_path: str, exp: int) -> str:
        msg = f"{clean_path}:{exp}".encode("utf-8")
        return hmac.new(
            self.settings.JWT_SECRET_KEY.encode("utf-8"),
            msg,
            hashlib.sha256,
        ).hexdigest()


storage_service = StorageService()
