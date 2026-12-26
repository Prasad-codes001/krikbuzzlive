from __future__ import annotations

from app.database import SessionLocal
from app.models import RoleChangeAudit
from conftest import admin_headers, fan_headers, signup


def _me(client, headers):
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["user"]


def _audit_count() -> int:
    db = SessionLocal()
    try:
        return db.query(RoleChangeAudit).count()
    finally:
        db.close()


def test_signup_ignores_privileged_role_input(client):
    response = client.post(
        "/api/auth/signup",
        json={
            "name": "Sneaky User",
            "email": "sneaky@example.com",
            "password": "secret123",
            "role": "admin",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["role"] == "fan"
    headers = {"Authorization": f"Bearer {body['token']}"}
    denied = client.get("/api/admin/users", headers=headers)
    assert denied.status_code == 403


def test_admin_user_listing_search_and_authorization(client):
    fan_headers(client, "Fan User", "fan@example.com")
    admin = admin_headers(client)

    forbidden = client.get("/api/admin/users", headers=fan_headers(client, "Other Fan", "other@example.com"))
    assert forbidden.status_code == 403
    assert client.get("/api/admin/users").status_code == 401

    listed = client.get("/api/admin/users", headers=admin)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == len(body["users"]) >= 2
    assert all("password" not in user and "passwordHash" not in user for user in body["users"])

    searched = client.get("/api/admin/users?search=other", headers=admin)
    assert searched.status_code == 200
    assert searched.json()["total"] == 1
    assert searched.json()["users"][0]["email"] == "other@example.com"

    by_query = client.get("/api/admin/users?q=admin@krikbuzz.com", headers=admin)
    assert by_query.status_code == 200
    assert any(u["role"] == "admin" for u in by_query.json()["users"])

    bad = client.post("/api/admin/users/does-not-exist/role", json={"role": "admin"}, headers=admin)
    assert bad.status_code == 404
    invalid = client.post(
        f"/api/admin/users/{_me(client, admin)['id']}/role",
        json={"role": "superuser"},
        headers=admin,
    )
    assert invalid.status_code == 422


def test_promote_and_demote_take_effect_immediately_with_audit(client):
    signup_data = signup(client, "Future Admin", "future-admin@example.com")
    user_id = signup_data["user"]["id"]
    user_headers = {"Authorization": f"Bearer {signup_data['token']}"}
    admin = admin_headers(client)

    assert client.get("/api/admin/users", headers=user_headers).status_code == 403
    before = _audit_count()

    promoted = client.post(
        f"/api/admin/users/{user_id}/role", json={"role": "admin"}, headers=admin
    )
    assert promoted.status_code == 200, promoted.text
    promoted_body = promoted.json()
    assert promoted_body["changed"] is True
    assert promoted_body["role"] == "admin"
    assert promoted_body["user"]["role"] == "admin"
    assert _audit_count() == before + 1

    # Existing fan JWT resolves the current DB role and now grants admin access.
    assert client.get("/api/admin/users", headers=user_headers).status_code == 200

    # Idempotent update reports unchanged and writes no extra audit row.
    again = client.post(
        f"/api/admin/users/{user_id}/role", json={"role": "admin"}, headers=admin
    )
    assert again.status_code == 200
    assert again.json()["changed"] is False
    assert _audit_count() == before + 1

    # The promoted user can read audit logs.
    logs = client.get("/api/admin/audit-logs", headers=user_headers)
    assert logs.status_code == 200
    assert logs.json()["auditLogs"][0]["targetUserId"] == user_id
    assert logs.json()["auditLogs"][0]["newRole"] == "admin"

    demoted = client.post(
        f"/api/admin/users/{user_id}/role", json={"role": "fan"}, headers=admin
    )
    assert demoted.status_code == 200, demoted.text
    assert demoted.json()["changed"] is True
    assert demoted.json()["role"] == "fan"
    assert _audit_count() == before + 2

    # Existing admin JWT is now denied; denials do not write audit rows.
    assert client.get("/api/admin/users", headers=user_headers).status_code == 403
    denied_update = client.post(
        f"/api/admin/users/{user_id}/role", json={"role": "admin"}, headers=user_headers
    )
    assert denied_update.status_code == 403
    assert _audit_count() == before + 2


def test_admin_cannot_demote_last_or_self(client):
    admin = admin_headers(client)
    admin_id = _me(client, admin)["id"]
    before = _audit_count()

    last_admin = client.post(
        f"/api/admin/users/{admin_id}/role", json={"role": "fan"}, headers=admin
    )
    assert last_admin.status_code == 409
    assert "last admin" in last_admin.json()["detail"].lower()
    assert _audit_count() == before

    second = signup(client, "Second Admin", "second-admin@example.com")
    second_id = second["user"]["id"]
    promoted = client.post(
        f"/api/admin/users/{second_id}/role", json={"role": "admin"}, headers=admin
    )
    assert promoted.status_code == 200

    # With two admins, self-demotion is still blocked to avoid accidental lockout.
    self_demote = client.post(
        f"/api/admin/users/{admin_id}/role", json={"role": "fan"}, headers=admin
    )
    assert self_demote.status_code == 409
    assert "own admin" in self_demote.json()["detail"].lower()
    assert _me(client, admin)["role"] == "admin"

    # Demoting the other admin works.
    other = client.post(
        f"/api/admin/users/{second_id}/role", json={"role": "fan"}, headers=admin
    )
    assert other.status_code == 200
    assert other.json()["role"] == "fan"
