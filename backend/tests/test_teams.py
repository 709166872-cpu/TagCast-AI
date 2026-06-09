"""Tests for team management: CRUD, member add/remove, permission checks."""

import pytest
from app.models.team import Team, TeamMember, TeamRole


# ──────────────────────── Fixtures ────────────────────────

@pytest.fixture
def team(db, admin_user):
    t = Team(name="Alpha Team", description="Test team", created_by=admin_user.id)
    db.add(t)
    db.flush()
    db.add(TeamMember(team_id=t.id, user_id=admin_user.id, role=TeamRole.OWNER))
    db.commit()
    db.refresh(t)
    return t


# ──────────────────────── Team CRUD ────────────────────────

def test_create_team(client, admin_headers):
    resp = client.post("/api/teams", headers=admin_headers, json={
        "name": "New Team",
        "description": "A test team",
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "New Team"


def test_create_team_non_admin_forbidden(client, user_headers):
    resp = client.post("/api/teams", headers=user_headers, json={
        "name": "Forbidden Team",
    })
    assert resp.status_code == 403


def test_create_duplicate_team_name(client, admin_headers, team):
    resp = client.post("/api/teams", headers=admin_headers, json={
        "name": "Alpha Team",
    })
    assert resp.status_code == 400


def test_list_teams_admin(client, admin_headers, team):
    resp = client.get("/api/teams", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1


def test_get_team(client, admin_headers, team):
    resp = client.get(f"/api/teams/{team.id}", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Alpha Team"
    assert resp.json()["member_count"] == 1  # owner


def test_get_team_not_found(client, admin_headers):
    resp = client.get("/api/teams/99999", headers=admin_headers)
    assert resp.status_code == 404


def test_get_team_non_member_forbidden(client, user_headers, team):
    resp = client.get(f"/api/teams/{team.id}", headers=user_headers)
    assert resp.status_code == 403


def test_update_team(client, admin_headers, team):
    resp = client.put(f"/api/teams/{team.id}", headers=admin_headers, json={
        "name": "Beta Team",
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "Beta Team"


def test_delete_team(client, admin_headers, team):
    resp = client.delete(f"/api/teams/{team.id}", headers=admin_headers)
    assert resp.status_code == 200


# ──────────────────────── Members ────────────────────────

def test_add_member(client, admin_headers, team, normal_user):
    resp = client.post(f"/api/teams/{team.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id,
        "role": "member",
    })
    assert resp.status_code == 200
    assert resp.json()["user_id"] == normal_user.id


def test_add_duplicate_member(client, admin_headers, team, normal_user):
    client.post(f"/api/teams/{team.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id, "role": "member",
    })
    resp = client.post(f"/api/teams/{team.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id, "role": "member",
    })
    assert resp.status_code == 400


def test_list_members(client, admin_headers, team):
    resp = client.get(f"/api/teams/{team.id}/members", headers=admin_headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 1  # owner


def test_remove_member(client, admin_headers, team, normal_user):
    client.post(f"/api/teams/{team.id}/members", headers=admin_headers, json={
        "user_id": normal_user.id, "role": "member",
    })
    resp = client.delete(f"/api/teams/{team.id}/members/{normal_user.id}", headers=admin_headers)
    assert resp.status_code == 200


def test_remove_owner_forbidden(client, admin_headers, team, admin_user):
    resp = client.delete(f"/api/teams/{team.id}/members/{admin_user.id}", headers=admin_headers)
    assert resp.status_code == 400
    assert "owner" in resp.json()["detail"].lower()


def test_remove_nonexistent_member(client, admin_headers, team):
    resp = client.delete(f"/api/teams/{team.id}/members/99999", headers=admin_headers)
    assert resp.status_code == 404
