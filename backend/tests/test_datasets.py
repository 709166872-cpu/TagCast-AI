import pytest
from app.models.dataset import Dataset, DatasetType, DatasetStatus
from app.routers.datasets import _json_to_flat_items, _load_records_from_text


# ──────── File parsing helpers (nested-JSON unwrap + malformed recovery) ────────

def test_flat_list_of_records():
    data = [{"q": "a?", "a": "yes"}, {"q": "b?", "a": "no"}]
    items = _json_to_flat_items(data)
    assert len(items) == 2 and items[0]["q"] == "a?"


def test_unwrap_single_key_wrapper_dict():
    # {"dialogue_library": [ records ]} → the inner records
    data = {"dialogue_library": [{"user_input": "hi", "character_output": "yo"}]}
    items = _json_to_flat_items(data)
    assert len(items) == 1
    assert set(items[0].keys()) == {"user_input", "character_output"}


def test_unwrap_list_of_wrapper_dicts():
    # [ {"dialogue_library": [ records ]} ] → flatten to inner records
    data = [{"dialogue_library": [
        {"user_input": "a", "character_output": "1"},
        {"user_input": "b", "character_output": "2"},
    ]}]
    items = _json_to_flat_items(data)
    assert len(items) == 2
    assert items[1]["user_input"] == "b"


def test_multikey_record_not_unwrapped():
    # A genuine record with a nested list must stay intact, not be split
    data = {"question": "pick one", "candidates": [{"text": "x"}, {"text": "y"}]}
    items = _json_to_flat_items(data)
    assert len(items) == 1 and items[0]["question"] == "pick one"


def test_load_malformed_txt_missing_commas():
    # Objects separated by missing commas (real-world export) — recover all
    content = '[\n  {"用户疑问":"基金?","职工回复":"长期","备注":"新人"}\n  {"用户疑问":"GDP?","职工回复":"总值","备注":"宏观"}\n]'
    items = _load_records_from_text(content, 10000)
    assert len(items) == 2
    assert items[0]["用户疑问"] == "基金?"
    assert items[1]["备注"] == "宏观"


@pytest.fixture
def sample_dataset(db, admin_user):
    ds = Dataset(
        name="Test Dataset",
        description="test",
        type=DatasetType.TEXT,
        status=DatasetStatus.PENDING,
        owner_id=admin_user.id,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


def test_list_datasets(client, admin_headers, sample_dataset):
    resp = client.get("/api/datasets", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1


def test_create_dataset(client, admin_headers):
    resp = client.post("/api/datasets", headers=admin_headers, json={
        "name": "New DS",
        "type": "text",
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "New DS"


def test_get_dataset(client, admin_headers, sample_dataset):
    resp = client.get(f"/api/datasets/{sample_dataset.id}", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Test Dataset"


def test_get_dataset_forbidden(client, user_headers, sample_dataset):
    resp = client.get(f"/api/datasets/{sample_dataset.id}", headers=user_headers)
    assert resp.status_code == 403


def test_update_dataset(client, admin_headers, sample_dataset):
    resp = client.put(f"/api/datasets/{sample_dataset.id}", headers=admin_headers, json={
        "name": "Updated Name"
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated Name"


def test_delete_dataset(client, admin_headers, sample_dataset):
    resp = client.delete(f"/api/datasets/{sample_dataset.id}", headers=admin_headers)
    assert resp.status_code == 200


def test_create_version(client, admin_headers, sample_dataset):
    resp = client.post(f"/api/datasets/{sample_dataset.id}/versions", headers=admin_headers, json={
        "version": "1.1.0",
        "description": "First snapshot",
    })
    assert resp.status_code == 200
    assert resp.json()["version"] == "1.1.0"


def test_create_duplicate_version(client, admin_headers, sample_dataset):
    client.post(f"/api/datasets/{sample_dataset.id}/versions", headers=admin_headers, json={
        "version": "1.0.0", "description": "v1"
    })
    resp = client.post(f"/api/datasets/{sample_dataset.id}/versions", headers=admin_headers, json={
        "version": "1.0.0", "description": "v1 dup"
    })
    assert resp.status_code == 400
