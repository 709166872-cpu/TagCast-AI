"""Tests for the label library (标签库) CRUD endpoints added in the rebuild."""


def test_create_and_get_label_set(client, admin_headers):
    resp = client.post("/api/labels", headers=admin_headers, json={
        "name": "Driving Classes",
        "modality": "image",
        "labels": [{"name": "car", "color": "#E60012"}, {"name": "person", "color": "#2563EB"}],
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Driving Classes"
    assert len(data["labels"]) == 2

    got = client.get(f"/api/labels/{data['id']}", headers=admin_headers)
    assert got.status_code == 200
    assert got.json()["modality"] == "image"


def test_list_label_sets_filter_by_modality(client, admin_headers):
    client.post("/api/labels", headers=admin_headers, json={"name": "Img Set", "modality": "image", "labels": []})
    client.post("/api/labels", headers=admin_headers, json={"name": "Generic Set", "modality": None, "labels": []})
    # image filter should include image-specific + generic (NULL modality) sets
    resp = client.get("/api/labels?modality=image", headers=admin_headers)
    assert resp.status_code == 200
    names = [s["name"] for s in resp.json()]
    assert "Img Set" in names and "Generic Set" in names


def test_update_and_delete_label_set(client, admin_headers):
    created = client.post("/api/labels", headers=admin_headers, json={"name": "Temp", "labels": []}).json()
    upd = client.put(f"/api/labels/{created['id']}", headers=admin_headers, json={"name": "Renamed"})
    assert upd.status_code == 200
    assert upd.json()["name"] == "Renamed"

    dele = client.delete(f"/api/labels/{created['id']}", headers=admin_headers)
    assert dele.status_code == 200
    assert client.get(f"/api/labels/{created['id']}", headers=admin_headers).status_code == 404
