"""Tests for the evaluation module: CRUD, status transitions, model registry."""

import pytest
from app.models.dataset import Dataset, DatasetType, DatasetStatus
from app.models.evaluation import EvaluationTask, ModelVersion


# ──────────────────────── Fixtures ────────────────────────

@pytest.fixture
def sample_dataset(db, admin_user):
    ds = Dataset(
        name="Eval Dataset", type=DatasetType.TEXT,
        status=DatasetStatus.COMPLETED, owner_id=admin_user.id,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


@pytest.fixture
def evaluation(db, admin_user, sample_dataset):
    ev = EvaluationTask(
        name="Accuracy Test",
        model_name="bert-base",
        model_version="1.0",
        dataset_id=sample_dataset.id,
        eval_type="auto",
        status="pending",
        created_by=admin_user.id,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


# ──────────────────────── Evaluation CRUD ────────────────────────

def test_create_evaluation(client, admin_headers, sample_dataset):
    resp = client.post("/api/evaluation/evaluations", headers=admin_headers, json={
        "name": "New Eval",
        "model_name": "gpt-2",
        "model_version": "0.1",
        "dataset_id": sample_dataset.id,
        "eval_type": "auto",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "New Eval"
    assert data["status"] == "pending"


def test_list_evaluations(client, admin_headers, evaluation):
    resp = client.get("/api/evaluation/evaluations", headers=admin_headers)
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


def test_get_evaluation(client, admin_headers, evaluation):
    resp = client.get(f"/api/evaluation/evaluations/{evaluation.id}", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Accuracy Test"


def test_get_evaluation_not_found(client, admin_headers):
    resp = client.get("/api/evaluation/evaluations/99999", headers=admin_headers)
    assert resp.status_code == 404


# ──────────────────────── Status Transitions ────────────────────────

def test_run_evaluation(client, admin_headers, evaluation):
    resp = client.post(f"/api/evaluation/evaluations/{evaluation.id}/run", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["status"] == "running"


def test_run_already_running(client, admin_headers, evaluation, db):
    evaluation.status = "running"
    db.commit()
    resp = client.post(f"/api/evaluation/evaluations/{evaluation.id}/run", headers=admin_headers)
    assert resp.status_code == 400


def test_complete_evaluation(client, admin_headers, evaluation, db):
    evaluation.status = "running"
    db.commit()
    resp = client.post(f"/api/evaluation/evaluations/{evaluation.id}/complete", headers=admin_headers, json={
        "overall_score": 0.95,
        "metrics": {"accuracy": 0.95, "f1": 0.93},
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "completed"
    assert data["overall_score"] == 0.95


def test_complete_not_running(client, admin_headers, evaluation):
    # pending → cannot complete directly
    resp = client.post(f"/api/evaluation/evaluations/{evaluation.id}/complete", headers=admin_headers, json={
        "overall_score": 0.5,
    })
    assert resp.status_code == 400


# ──────────────────────── Comparison ────────────────────────

def test_compare_evaluations(client, admin_headers, db, admin_user, sample_dataset):
    ev1 = EvaluationTask(name="E1", model_name="m1", status="completed",
                         overall_score=0.9, created_by=admin_user.id)
    ev2 = EvaluationTask(name="E2", model_name="m2", status="completed",
                         overall_score=0.85, created_by=admin_user.id)
    db.add_all([ev1, ev2])
    db.commit()

    resp = client.post("/api/evaluation/evaluations/compare", headers=admin_headers, json={
        "evaluation_ids": [ev1.id, ev2.id],
    })
    assert resp.status_code == 200
    assert len(resp.json()["comparison"]) == 2


def test_compare_needs_at_least_two(client, admin_headers, evaluation):
    resp = client.post("/api/evaluation/evaluations/compare", headers=admin_headers, json={
        "evaluation_ids": [evaluation.id],
    })
    assert resp.status_code == 400


# ──────────────────────── Metrics List ────────────────────────

def test_list_metrics(client, admin_headers):
    resp = client.get("/api/evaluation/evaluations/metrics", headers=admin_headers)
    assert resp.status_code == 200
    metrics = resp.json()["metrics"]
    assert len(metrics) >= 5
    keys = [m["key"] for m in metrics]
    assert "accuracy" in keys
    assert "f1" in keys


# ──────────────────────── Model Registry ────────────────────────

def test_register_model(client, admin_headers):
    resp = client.post("/api/evaluation/models", headers=admin_headers, json={
        "model_name": "resnet-50",
        "version": "1.0",
        "description": "Image classifier",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["model_name"] == "resnet-50"
    assert data["status"] == "registered"


def test_list_models(client, admin_headers, db, admin_user):
    db.add(ModelVersion(model_name="test-model", version="1.0", created_by=admin_user.id))
    db.commit()
    resp = client.get("/api/evaluation/models", headers=admin_headers)
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


def test_deploy_model(client, admin_headers, db, admin_user):
    model = ModelVersion(model_name="deploy-model", version="2.0", created_by=admin_user.id)
    db.add(model)
    db.commit()
    db.refresh(model)

    resp = client.post(f"/api/evaluation/models/{model.id}/deploy", headers=admin_headers)
    assert resp.status_code == 200

    get_resp = client.get(f"/api/evaluation/models/{model.id}", headers=admin_headers)
    assert get_resp.json()["status"] == "deployed"


def test_offline_model(client, admin_headers, db, admin_user):
    model = ModelVersion(model_name="offline-model", version="1.0",
                         status="deployed", created_by=admin_user.id)
    db.add(model)
    db.commit()
    db.refresh(model)

    resp = client.post(f"/api/evaluation/models/{model.id}/offline", headers=admin_headers)
    assert resp.status_code == 200

    get_resp = client.get(f"/api/evaluation/models/{model.id}", headers=admin_headers)
    assert get_resp.json()["status"] == "offline"
