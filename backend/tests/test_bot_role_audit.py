"""Bot が付け外ししたロールの記録（POST /api/v1/members/internal/role-audit-logs）のテスト（#229）"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import roles as roles_api
from app.db import audit_repository
from tests.fake_role_db import FakeRoleDB

PATH = "/api/v1/members/internal/role-audit-logs"
SECRET = "test-secret-for-internal-api-0123456789"
REQUEST_ID = "00000000-0000-4000-8000-000000000001"


@pytest.fixture
def db(monkeypatch):
	fake = FakeRoleDB()
	monkeypatch.setattr(audit_repository, "_connect", fake.connect)
	monkeypatch.setenv("SHARED_SECRET", SECRET)
	monkeypatch.setattr("app.core.shared_secret.SHARED_SECRET", SECRET, raising=False)
	return fake


def _post(body, secret=SECRET):
	return TestClient(main.app).post(PATH, json=body, headers={"Authorization": f"Bearer {secret}"})


def _body(**kwargs):
	return {"operation": "bot_reconcile", "changes": [{"discord_id": "1", "added": ["22", "11"], "removed": []}], **kwargs}


def test_changes_are_recorded_with_request_id_of_push(db):
	body = _body(request_id=REQUEST_ID)
	body["changes"].append({"discord_id": "2", "added": [], "removed": []})

	res = _post(body)

	assert (res.status_code, res.json()) == (200, {"ok": True, "recorded": 1})
	assert db.audit_logs == [{
		"request_id": REQUEST_ID, "operation": "bot_reconcile", "system": "discord",
		"target_type": "member_roles", "target_id": "1", "action": "update",
		"before": None, "after": {"added": ["11", "22"], "removed": []},
		"actor_sub": "internal-service", "actor_discord_id": None,
	}]


def test_request_id_is_created_when_not_given(db):
	assert _post(_body(operation="bot_member_join")).status_code == 200
	assert db.audit_logs[0]["operation"] == "bot_member_join"
	assert db.audit_logs[0]["request_id"]


def test_wrong_secret_is_rejected(db):
	assert _post(_body(), secret="wrong").status_code in (401, 403)
	assert db.audit_logs == []


@pytest.mark.parametrize("extra", [
	{"operation": "push"}, {"request_id": "x"}, {"changes": [{"discord_id": "name"}]}, {"changes": [{"discord_id": "1", "added": ["name"]}]},
])
def test_invalid_values_are_rejected(db, extra):
	assert _post(_body(**extra)).status_code == 422
	assert db.audit_logs == []


def test_db_failure_returns_500(db):
	db.fail_audit_insert = True
	res = _post(_body())
	assert (res.status_code, res.json()) == (500, {"detail": "Failed to record role changes"})


@pytest.mark.asyncio
async def test_push_request_id_is_passed_to_bot():
	with patch.object(roles_api.httpx.AsyncClient, "post", new_callable=AsyncMock) as post:
		await roles_api._notify_bot_to_reconcile(REQUEST_ID)
	assert post.await_args.kwargs["json"] == {"action": "sync_roles", "request_id": REQUEST_ID}
