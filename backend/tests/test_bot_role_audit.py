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


def test_resent_changes_are_recorded_once(db):
	"""記録したあとに応答だけが失われると、Bot は同じ request_id で送り直す"""
	assert _post(_body(request_id=REQUEST_ID)).json() == {"ok": True, "recorded": 1}
	assert _post(_body(request_id=REQUEST_ID)).json() == {"ok": True, "recorded": 0}
	assert len(db.audit_logs) == 1
	assert db.advisory_locks == [f"bot-role-audit:{REQUEST_ID}"] * 2

	# 別の変更（request_id が違うもの）は記録する
	assert _post(_body(request_id=REQUEST_ID.replace("1", "2"))).json() == {"ok": True, "recorded": 1}


def test_changes_of_push_itself_do_not_prevent_recording(db):
	"""push が同じ request_id・同じメンバーで記録した行があっても、Bot の分は記録する"""
	audit = audit_repository.AuditContext(REQUEST_ID, "sub-1", "1", "push")
	audit_repository.record_audit_logs(audit, [
		audit_repository.AuditLog("discord", "member_roles", "1", "update", None, {"added": ["33"], "removed": []}),
	])
	assert _post(_body(request_id=REQUEST_ID)).json() == {"ok": True, "recorded": 1}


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
