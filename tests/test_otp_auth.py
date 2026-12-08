"""
Automated end-to-end tests for DermaScan AI Real Email (SMTP) OTP System:
- Verifies OTP is NEVER exposed in API responses (no demo_otp leak)
- Verifies mobile OTP channel is cleanly rejected (Email OTP only)
- Verifies clean 503 error when SMTP credentials are not configured
- Verifies real Email OTP delivery via SMTP (`smtplib.SMTP`), wrong-code rejection,
  valid verification, single-use replay prevention, and resend cooldown (429)
"""

from __future__ import annotations

import re
import secrets
import smtplib
import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.db import SessionLocal
from app.main import app
from app.models.tables import OtpChallenge, User


def test_unconfigured_smtp_returns_503_and_mobile_rejected(monkeypatch):
    for var in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv(var, "")

    with TestClient(app) as client:
        r_cfg = client.get("/api/auth/otp/config")
        assert r_cfg.status_code == 200
        assert r_cfg.json()["email_smtp_configured"] is False

        r_e = client.post(
            "/api/auth/otp/send",
            json={"channel": "email", "destination": "user@example.com"},
        )
        assert r_e.status_code == 503
        assert "demo_otp" not in r_e.text

        # Mobile channel removed -> cleanly rejected with 400
        r_m = client.post(
            "/api/auth/otp/send",
            json={"channel": "mobile", "destination": "+919876543210"},
        )
        assert r_m.status_code == 400


def test_real_smtp_email_otp_full_flow(monkeypatch):
    tag = secrets.token_hex(4)
    test_email = f"otp_{tag}@example.com"
    created_usernames = []
    sent_emails = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, user, pwd):
            assert user == "sender@gmail.com"
            assert pwd == "app-password-16ch"

        def send_message(self, msg):
            sent_emails.append({"to": msg["To"], "subject": msg["Subject"]})

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-16ch")
    monkeypatch.setenv("SMTP_USE_SSL", "false")

    with TestClient(app) as client:
        try:
            r_cfg = client.get("/api/auth/otp/config")
            assert r_cfg.status_code == 200
            assert r_cfg.json()["email_smtp_configured"] is True

            assert client.post(
                "/api/auth/otp/send",
                json={"channel": "email", "destination": "not-an-email"},
            ).status_code == 400

            r_esend = client.post(
                "/api/auth/otp/send",
                json={"channel": "email", "destination": test_email, "purpose": "login"},
            )
            assert r_esend.status_code == 200, r_esend.text
            ed = r_esend.json()
            assert ed["delivery_mode"] == "smtp"
            assert "demo_otp" not in ed
            assert len(sent_emails) == 1
            email_code = re.search(r"\b(\d{6})\b", sent_emails[0]["subject"]).group(1)
            assert email_code not in r_esend.text

            # Cooldown
            assert client.post(
                "/api/auth/otp/send",
                json={"channel": "email", "destination": test_email, "purpose": "login"},
            ).status_code == 429

            # Wrong code
            wrong = "000000" if email_code != "000000" else "999999"
            assert client.post(
                "/api/auth/otp/verify",
                json={"channel": "email", "destination": test_email, "code": wrong, "purpose": "login"},
            ).status_code == 400

            # Valid Email OTP -> verified session
            uname = f"realotp_{tag}"
            r_ever = client.post(
                "/api/auth/otp/verify",
                json={
                    "channel": "email",
                    "destination": test_email,
                    "code": email_code,
                    "purpose": "login",
                    "username": uname,
                },
            )
            assert r_ever.status_code == 200, r_ever.text
            ev = r_ever.json()
            assert ev["user"]["email_verified"] is True
            assert ev["access_token"]
            created_usernames.append(uname)

            # Single-use replay blocked
            assert client.post(
                "/api/auth/otp/verify",
                json={"channel": "email", "destination": test_email, "code": email_code, "purpose": "login"},
            ).status_code == 400
        finally:
            db = SessionLocal()
            try:
                if created_usernames:
                    db.query(User).filter(User.username.in_(created_usernames)).delete(synchronize_session=False)
                db.query(OtpChallenge).filter(OtpChallenge.destination == test_email).delete(synchronize_session=False)
                db.commit()
            finally:
                db.close()
