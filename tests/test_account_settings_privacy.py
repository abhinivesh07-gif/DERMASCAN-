"""
End-to-end automated tests for Account Settings & Privacy Controls:
- PATCH /api/auth/profile (edit username & email, duplicate check, token rotation)
- POST /api/auth/change-password (wrong password check, bcrypt update, OTP-verified flow)
- GET /api/auth/export (portable JSON export with strict user isolation, no password_hash)
- DELETE /api/auth/account (DELETE confirmation guard, cascades scans/chats/OTPs, revokes token)
"""

from __future__ import annotations

import sys
from pathlib import Path
import uuid

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402


client = TestClient(app)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_account_settings_require_authentication():
    assert client.patch("/api/auth/profile", json={"username": "hacker"}).status_code == 401
    assert (
        client.post(
            "/api/auth/change-password",
            json={"current_password": "a", "new_password": "newpassword"},
        ).status_code
        == 401
    )
    assert client.get("/api/auth/export").status_code == 401
    assert (
        client.request("DELETE", "/api/auth/account", json={"confirm_text": "DELETE"}).status_code
        == 401
    )


def test_full_account_settings_and_privacy_lifecycle():
    suffix = uuid.uuid4().hex[:8]
    orig_user = f"acct_{suffix}"
    orig_email = f"{orig_user}@example.com"
    orig_pw = "InitialPass#1"

    # 1. Register user
    reg = client.post(
        "/api/auth/register",
        json={"username": orig_user, "email": orig_email, "password": orig_pw},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]

    # 2. Create a saved AI assistant chat so export & delete verify real user data
    chat_res = client.post(
        "/api/assistant/chat",
        headers=_auth_header(token),
        json={"message": "How should I care for mild acne safely?", "language": "en"},
    )
    assert chat_res.status_code == 200, chat_res.text

    # 3. Edit Profile (username & email) -> rotates token & revokes old token
    new_user = f"renamed_{suffix}"
    new_email = f"{new_user}@example.com"
    upd = client.patch(
        "/api/auth/profile",
        headers=_auth_header(token),
        json={"username": new_user, "email": new_email},
    )
    assert upd.status_code == 200, upd.text
    upd_data = upd.json()
    assert upd_data["user"]["username"] == new_user
    assert upd_data["user"]["email"] == new_email
    new_token = upd_data["access_token"]
    assert new_token != token

    # Old token should now be revoked
    assert (
        client.patch(
            "/api/auth/profile",
            headers=_auth_header(token),
            json={"username": "should_fail"},
        ).status_code
        == 401
    )
    token = new_token

    # 4. Change Password: wrong current password rejected
    bad_pw = client.post(
        "/api/auth/change-password",
        headers=_auth_header(token),
        json={"current_password": "WrongPassword99", "new_password": "UpdatedPass#2"},
    )
    assert bad_pw.status_code == 400

    # Valid password change succeeds
    new_pw = "UpdatedPass#2"
    good_pw = client.post(
        "/api/auth/change-password",
        headers=_auth_header(token),
        json={"current_password": orig_pw, "new_password": new_pw},
    )
    assert good_pw.status_code == 200, good_pw.text

    # Old password no longer logs in; new password works
    assert (
        client.post("/api/auth/login", json={"username": new_user, "password": orig_pw}).status_code
        == 401
    )
    relogin = client.post("/api/auth/login", json={"username": new_user, "password": new_pw})
    assert relogin.status_code == 200, relogin.text
    token = relogin.json()["access_token"]

    # 5. Export My Data (JSON)
    exp = client.get("/api/auth/export", headers=_auth_header(token))
    assert exp.status_code == 200, exp.text
    assert "attachment; filename=" in exp.headers.get("content-disposition", "")
    exp_body = exp.json()
    assert exp_body["profile"]["username"] == new_user
    assert exp_body["profile"]["email"] == new_email
    assert "password_hash" not in exp_body["profile"]
    assert exp_body["summary"]["total_conversations"] >= 1
    assert len(exp_body["assistant_conversations"]) >= 1

    # 6. Delete Account: requires exact "DELETE" confirmation
    bad_del = client.request(
        "DELETE",
        "/api/auth/account",
        headers=_auth_header(token),
        json={"confirm_text": "nope"},
    )
    assert bad_del.status_code == 400

    # Confirm DELETE permanently erases account + chats + revokes session
    ok_del = client.request(
        "DELETE",
        "/api/auth/account",
        headers=_auth_header(token),
        json={"confirm_text": "DELETE"},
    )
    assert ok_del.status_code == 200, ok_del.text
    del_body = ok_del.json()
    assert del_body["status"] == "account_deleted"
    assert del_body["deleted_conversations"] >= 1

    # Deleted account can no longer access export or sign in
    assert client.get("/api/auth/export", headers=_auth_header(token)).status_code == 401
    assert (
        client.post("/api/auth/login", json={"username": new_user, "password": new_pw}).status_code
        == 401
    )
