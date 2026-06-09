"""Tests for file upload parsing and dataset export."""

import io
import json
import os
import pytest
from app.models.dataset import Dataset, DatasetType, DatasetStatus, DatasetSample


@pytest.fixture
def empty_dataset(db, admin_user):
    ds = Dataset(
        name="Upload Test",
        type=DatasetType.TEXT,
        status=DatasetStatus.PENDING,
        owner_id=admin_user.id,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


# ──────────────────────── JSONL Upload ────────────────────────

def test_upload_jsonl(client, admin_headers, empty_dataset):
    content = '{"text": "hello"}\n{"text": "world"}\n'
    resp = client.post(
        f"/api/datasets/{empty_dataset.id}/upload",
        headers=admin_headers,
        files={"file": ("data.jsonl", io.BytesIO(content.encode()), "application/x-ndjson")},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["samples_created"] == 2
    assert data["filename"] == "data.jsonl"


# ──────────────────────── JSON Upload ────────────────────────

def test_upload_json_array(client, admin_headers, empty_dataset):
    content = json.dumps([{"a": 1}, {"a": 2}, {"a": 3}])
    resp = client.post(
        f"/api/datasets/{empty_dataset.id}/upload",
        headers=admin_headers,
        files={"file": ("data.json", io.BytesIO(content.encode()), "application/json")},
    )
    assert resp.status_code == 200
    assert resp.json()["samples_created"] == 3


def test_upload_json_single_object(client, admin_headers, empty_dataset):
    content = json.dumps({"key": "value"})
    resp = client.post(
        f"/api/datasets/{empty_dataset.id}/upload",
        headers=admin_headers,
        files={"file": ("single.json", io.BytesIO(content.encode()), "application/json")},
    )
    assert resp.status_code == 200
    assert resp.json()["samples_created"] == 1


# ──────────────────────── CSV Upload ────────────────────────

def test_upload_csv(client, admin_headers, empty_dataset):
    content = "name,score\nalice,90\nbob,85\n"
    resp = client.post(
        f"/api/datasets/{empty_dataset.id}/upload",
        headers=admin_headers,
        files={"file": ("data.csv", io.BytesIO(content.encode()), "text/csv")},
    )
    assert resp.status_code == 200
    assert resp.json()["samples_created"] == 2


# ──────────────────────── TXT Upload ────────────────────────

def test_upload_txt(client, admin_headers, empty_dataset):
    content = "first line\nsecond line\n\nthird line\n"
    resp = client.post(
        f"/api/datasets/{empty_dataset.id}/upload",
        headers=admin_headers,
        files={"file": ("text.txt", io.BytesIO(content.encode()), "text/plain")},
    )
    assert resp.status_code == 200
    assert resp.json()["samples_created"] == 3  # blank line skipped


# ──────────────────────── Validation ────────────────────────

def test_upload_disallowed_extension(client, admin_headers, empty_dataset):
    resp = client.post(
        f"/api/datasets/{empty_dataset.id}/upload",
        headers=admin_headers,
        files={"file": ("evil.exe", io.BytesIO(b"MZ\x90"), "application/octet-stream")},
    )
    assert resp.status_code == 400


def test_upload_to_nonexistent_dataset(client, admin_headers):
    resp = client.post(
        "/api/datasets/99999/upload",
        headers=admin_headers,
        files={"file": ("data.txt", io.BytesIO(b"hello"), "text/plain")},
    )
    assert resp.status_code == 404


def test_upload_forbidden_for_non_owner(client, user_headers, empty_dataset):
    resp = client.post(
        f"/api/datasets/{empty_dataset.id}/upload",
        headers=user_headers,
        files={"file": ("data.txt", io.BytesIO(b"hello"), "text/plain")},
    )
    assert resp.status_code == 403


# ──────────────────────── Export ────────────────────────

def test_export_jsonl(client, admin_headers, empty_dataset, db):
    # Add some samples
    for i in range(3):
        db.add(DatasetSample(
            dataset_id=empty_dataset.id,
            sample_index=i + 1,
            raw_data={"text": f"sample {i}"},
        ))
    db.commit()

    resp = client.get(f"/api/datasets/{empty_dataset.id}/export?format=jsonl", headers=admin_headers)
    assert resp.status_code == 200
    lines = resp.text.strip().split("\n")
    assert len(lines) == 3
    first = json.loads(lines[0])
    assert "data" in first
    assert "id" in first


def test_export_empty_dataset(client, admin_headers, empty_dataset):
    resp = client.get(f"/api/datasets/{empty_dataset.id}/export", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.text.strip() == ""


def test_export_forbidden(client, user_headers, empty_dataset):
    resp = client.get(f"/api/datasets/{empty_dataset.id}/export", headers=user_headers)
    assert resp.status_code == 403
