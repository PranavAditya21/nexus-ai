"""Phase 1 tests: Health, Argon2/JWT Security, Auth, and Workspace Isolation."""

from fastapi.testclient import TestClient

from app.core.security import hash_password, verify_password


def _register_user(client: TestClient, email: str, password: str = "StrongPass123!", full_name: str = "Test User") -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_health_endpoints(client: TestClient) -> None:
    live = client.get("/health")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ready"
    assert body["database"] == "connected"
    assert body["dialect"] == "sqlite"
    assert isinstance(body["latency_ms"], float)


def test_argon2_password_hashing() -> None:
    hashed = hash_password("MySecurePassword!99")
    assert hashed.startswith("$argon2")
    assert verify_password("MySecurePassword!99", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_register_login_refresh_and_me(client: TestClient) -> None:
    reg = _register_user(client, "researcher@nexus.ai", full_name="Alice Researcher")
    assert reg["user"]["email"] == "researcher@nexus.ai"
    assert "access_token" in reg
    assert "refresh_token" in reg

    # Duplicate email returns 409 Conflict
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "researcher@nexus.ai", "password": "StrongPass123!"},
    )
    assert dup.status_code == 409

    # Wrong password returns 401
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "researcher@nexus.ai", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Valid login
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "researcher@nexus.ai", "password": "StrongPass123!"},
    )
    assert login_resp.status_code == 200
    tokens = login_resp.json()

    # /me with access token succeeds
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "researcher@nexus.ai"

    # Using refresh token as Bearer access token must fail
    bad_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert bad_me.status_code == 401

    # Refresh endpoint issues new tokens
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert "access_token" in refreshed.json()


def test_workspace_crud_and_isolation(client: TestClient) -> None:
    alice = _register_user(client, "alice@nexus.ai", full_name="Alice")
    bob = _register_user(client, "bob@nexus.ai", full_name="Bob")
    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

    # Alice creates a workspace
    create_resp = client.post(
        "/api/v1/workspaces",
        json={"name": "LLM Agents Research", "description": "Papers on agentic RAG"},
        headers=alice_headers,
    )
    assert create_resp.status_code == 201
    ws = create_resp.json()
    ws_id = ws["id"]
    assert ws["name"] == "LLM Agents Research"
    assert ws["owner_id"] == alice["user"]["id"]

    # Alice sees her workspace
    list_alice = client.get("/api/v1/workspaces", headers=alice_headers)
    assert list_alice.status_code == 200
    assert list_alice.json()["total"] == 1

    # Bob sees zero workspaces and cannot read, update, or delete Alice's workspace
    list_bob = client.get("/api/v1/workspaces", headers=bob_headers)
    assert list_bob.status_code == 200
    assert list_bob.json()["total"] == 0

    assert client.get(f"/api/v1/workspaces/{ws_id}", headers=bob_headers).status_code == 404
    assert (
        client.patch(f"/api/v1/workspaces/{ws_id}", json={"name": "Hacked"}, headers=bob_headers).status_code
        == 404
    )
    assert client.delete(f"/api/v1/workspaces/{ws_id}", headers=bob_headers).status_code == 404

    # Alice updates and deletes her workspace
    patch_resp = client.patch(
        f"/api/v1/workspaces/{ws_id}",
        json={"name": "Enterprise Agentic RAG"},
        headers=alice_headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Enterprise Agentic RAG"

    del_resp = client.delete(f"/api/v1/workspaces/{ws_id}", headers=alice_headers)
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/workspaces/{ws_id}", headers=alice_headers).status_code == 404
