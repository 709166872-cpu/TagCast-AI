def test_list_users_admin(client, admin_headers, admin_user):
    resp = client.get("/api/users", headers=admin_headers)
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


def test_list_users_non_admin_forbidden(client, user_headers):
    resp = client.get("/api/users", headers=user_headers)
    assert resp.status_code == 403


def test_get_own_user(client, user_headers, normal_user):
    resp = client.get(f"/api/users/{normal_user.id}", headers=user_headers)
    assert resp.status_code == 200
    assert resp.json()["username"] == "user_test"


def test_get_other_user_forbidden(client, user_headers, admin_user):
    resp = client.get(f"/api/users/{admin_user.id}", headers=user_headers)
    assert resp.status_code == 403


def test_change_password(client, user_headers, normal_user):
    resp = client.post("/api/users/me/password", headers=user_headers, json={
        "old_password": "User123!@#",
        "new_password": "NewPass1!@#",
    })
    assert resp.status_code == 200

    login_resp = client.post("/api/auth/login", json={
        "username": "user_test",
        "password": "NewPass1!@#",
    })
    assert login_resp.status_code == 200


def test_change_password_wrong_old(client, user_headers):
    resp = client.post("/api/users/me/password", headers=user_headers, json={
        "old_password": "Wrong1!@#",
        "new_password": "NewPass1!@#",
    })
    assert resp.status_code == 400
