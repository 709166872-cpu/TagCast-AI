from app.utils.security import get_password_hash


def test_register_success(client):
    resp = client.post("/api/auth/register", json={
        "username": "newuser",
        "email": "new@example.com",
        "password": "Secure1!pass",
        "role": "annotator",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["username"] == "newuser"
    assert data["role"] == "annotator"


def test_register_admin_role_blocked(client):
    resp = client.post("/api/auth/register", json={
        "username": "hacker",
        "email": "hacker@example.com",
        "password": "Secure1!pass",
        "role": "admin",
    })
    assert resp.status_code == 403


def test_register_duplicate_username(client):
    payload = {
        "username": "dup",
        "email": "dup@example.com",
        "password": "Secure1!pass",
        "role": "annotator",
    }
    client.post("/api/auth/register", json=payload)
    resp = client.post("/api/auth/register", json=payload)
    assert resp.status_code == 400


def test_login_success(client, normal_user):
    resp = client.post("/api/auth/login", json={
        "username": "user_test",
        "password": "User123!@#",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data


def test_login_wrong_password(client, normal_user):
    resp = client.post("/api/auth/login", json={
        "username": "user_test",
        "password": "WrongPass1!",
    })
    assert resp.status_code == 401


def test_me_endpoint(client, user_headers, normal_user):
    resp = client.get("/api/auth/me", headers=user_headers)
    assert resp.status_code == 200
    assert resp.json()["username"] == "user_test"


def test_me_no_auth(client):
    resp = client.get("/api/auth/me")
    # HTTPBearer returns 401 (not 403) when no credentials are provided
    assert resp.status_code in (401, 403)


def test_refresh_token(client, normal_user):
    login_resp = client.post("/api/auth/login", json={
        "username": "user_test",
        "password": "User123!@#",
    })
    refresh = login_resp.json()["refresh_token"]
    resp = client.post("/api/auth/refresh", headers={
        "Authorization": f"Bearer {refresh}"
    })
    assert resp.status_code == 200
    assert "access_token" in resp.json()
