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


def test_login_rejects_wrong_password_and_invalid_bearer_token():
    tag = secrets.token_hex(4)
    uname = f"sec_{tag}"
    email = f"sec_{tag}@example.com"
    good_pw = "CorrectHorse!92"
    uid = None

    with TestClient(app) as client:
        try:
            r_reg = client.post(
                "/api/auth/register",
                json={"username": uname, "email": email, "password": good_pw},
            )
            assert r_reg.status_code == 201, r_reg.text
            uid = r_reg.json()["user"]["id"]

            # Wrong password, wrong case, trailing space, empty password, and unknown user MUST all return 401
            for bad_user, bad_pw in (
                (uname, "WrongPass123!"),
                (email, "WrongPass123!"),
                (uname, good_pw.upper()),
                (uname, good_pw + " "),
                (uname, ""),
                (f"missing_{tag}", good_pw),
            ):
                r_bad = client.post("/api/auth/login", json={"username": bad_user, "password": bad_pw})
                assert r_bad.status_code == 401, f"Expected 401 for {(bad_user, bad_pw)!r}, got {r_bad.status_code}"
                assert "access_token" not in r_bad.text

            # Correct password succeeds (also with case-insensitive username)
            r_ok = client.post("/api/auth/login", json={"username": uname.upper(), "password": good_pw})
            assert r_ok.status_code == 200, r_ok.text
            assert r_ok.json().get("access_token")

            # Tampered / invalid Bearer token MUST return 401 even when valid X-User-Id is sent
            r_me = client.get(
                "/api/auth/me",
                headers={
                    "Authorization": "Bearer tampered.invalid.token",
                    "X-User-Id": str(uid),
                },
            )
            assert r_me.status_code == 401, f"Expected 401 on invalid bearer token, got {r_me.status_code}"
        finally:
            if uid is not None:
                client.delete(f"/api/users/{uid}")


def test_otp_resend_invalidates_previous_otp_strictly(monkeypatch):
    from datetime import datetime, timedelta, timezone

    tag = secrets.token_hex(4)
    test_email = f"resend_{tag}@example.com"
    uname = f"resend_{tag}"
    sent_emails = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, user, pwd):
            pass

        def send_message(self, msg):
            sent_emails.append({"to": msg["To"], "subject": msg["Subject"]})

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-16ch")
    monkeypatch.setenv("SMTP_USE_SSL", "false")
    monkeypatch.setenv("EMAIL_WEBHOOK_URL", "")
    monkeypatch.setenv("BREVO_API_KEY", "")
    monkeypatch.setenv("RESEND_API_KEY", "")

    def _backdate_latest():
        db = SessionLocal()
        try:
            row = (
                db.query(OtpChallenge)
                .filter(OtpChallenge.destination == test_email)
                .order_by(OtpChallenge.id.desc())
                .first()
            )
            assert row is not None
            row.created_at = datetime.now(timezone.utc) - timedelta(seconds=30)
            db.commit()
            return row.id
        finally:
            db.close()

    with TestClient(app) as client:
        uid = None
        try:
            # --- Part A: Login / Verify OTP Resend ---
            r1 = client.post(
                "/api/auth/otp/send",
                json={"channel": "email", "destination": test_email, "purpose": "login"},
            )
            assert r1.status_code == 200, r1.text
            cid1 = r1.json()["challenge_id"]
            code1 = re.search(r"\b(\d{6})\b", sent_emails[-1]["subject"]).group(1)

            _backdate_latest()
            r2 = client.post(
                "/api/auth/otp/send",
                json={"channel": "email", "destination": test_email, "purpose": "login"},
            )
            assert r2.status_code == 200, r2.text
            cid2 = r2.json()["challenge_id"]
            code2 = re.search(r"\b(\d{6})\b", sent_emails[-1]["subject"]).group(1)
            assert cid2 > cid1
            assert code2 != code1

            # Challenge 1 must be marked used immediately
            db = SessionLocal()
            try:
                old_row = db.query(OtpChallenge).filter(OtpChallenge.id == cid1).first()
                assert old_row is not None and old_row.used == 1
            finally:
                db.close()

            # Old OTP code1 MUST fail (both with and without old challenge_id)
            assert client.post(
                "/api/auth/otp/verify",
                json={"channel": "email", "destination": test_email, "code": code1, "purpose": "login"},
            ).status_code == 400
            assert client.post(
                "/api/auth/otp/verify",
                json={
                    "channel": "email",
                    "destination": test_email,
                    "code": code1,
                    "purpose": "login",
                    "challenge_id": cid1,
                },
            ).status_code == 400
            # New OTP code2 with stale challenge_id1 MUST fail
            assert client.post(
                "/api/auth/otp/verify",
                json={
                    "channel": "email",
                    "destination": test_email,
                    "code": code2,
                    "purpose": "login",
                    "challenge_id": cid1,
                },
            ).status_code == 400

            # Only latest code2 + cid2 succeeds
            r_ok = client.post(
                "/api/auth/otp/verify",
                json={
                    "channel": "email",
                    "destination": test_email,
                    "code": code2,
                    "purpose": "login",
                    "username": uname,
                    "challenge_id": cid2,
                },
            )
            assert r_ok.status_code == 200, r_ok.text
            uid = r_ok.json()["user"]["id"]

            # --- Part B: Forgot-Password Reset OTP Resend ---
            _backdate_latest()
            rp1 = client.post("/api/auth/forgot-password", json={"email": test_email})
            assert rp1.status_code == 200, rp1.text
            rcode1 = re.search(r"\b(\d{6})\b", sent_emails[-1]["subject"]).group(1)

            _backdate_latest()
            rp2 = client.post("/api/auth/forgot-password", json={"email": test_email})
            assert rp2.status_code == 200, rp2.text
            rcode2 = re.search(r"\b(\d{6})\b", sent_emails[-1]["subject"]).group(1)
            assert rcode2 != rcode1

            # Old reset code1 MUST fail
            assert client.post(
                "/api/auth/reset-password",
                json={"email": test_email, "code": rcode1, "new_password": "NewPassword!42"},
            ).status_code == 400

            # Latest reset code2 succeeds
            r_rst = client.post(
                "/api/auth/reset-password",
                json={"email": test_email, "code": rcode2, "new_password": "NewPassword!42"},
            )
            assert r_rst.status_code == 200, r_rst.text
        finally:
            db = SessionLocal()
            try:
                if uid is not None:
                    db.query(User).filter(User.id == uid).delete(synchronize_session=False)
                db.query(OtpChallenge).filter(OtpChallenge.destination == test_email).delete(synchronize_session=False)
                db.commit()
            finally:
                db.close()
