"""入会費の支払い記録の取り消しと履歴（#349、#365）

SQL の動きは PostgreSQL で確かめるため（test_people.py）、ここでは条件の判定・監査ログ・API の応答を確かめる。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.v1 import members as members_api
from app.core.auth import get_current_principal
from app.core.exceptions import PaymentRecordError
from app.db import payment_repository as repo
from app.db.audit_repository import AuditContext

DAY = datetime(2026, 4, 10, tzinfo=timezone.utc)
AUDIT = AuditContext("req", "sub-a", "100", "payment_record")
MEMO, REASON = "dummy-memo", "dummy-reason"


@pytest.fixture
def cur(monkeypatch):
	conn = MagicMock()
	conn.__enter__.return_value = conn
	conn.__exit__.return_value = False
	cursor = conn.cursor.return_value.__enter__.return_value
	conn.cursor.return_value.__exit__.return_value = False
	cursor.connection_mock = conn
	monkeypatch.setattr(repo, "_connect", lambda: conn)
	return cursor


def _logs(cur):
	"""監査ログに書いた (target_type, target_id, action, before, after)"""
	calls = [c.args for c in cur.execute.call_args_list if "INSERT INTO role_audit_logs" in c.args[0]]
	return [(p[3], p[4], p[5], *(json.loads(v) if v else None for v in p[6:8])) for _, p in calls]


def _voided(cur):
	"""取り消した支払いの (取り消した人, 理由, 支払いの ID)"""
	return [c.args[1] for c in cur.execute.call_args_list if c.args[0].startswith("UPDATE payments SET voided_at")]


def test_register_records_history_in_the_same_transaction(cur, caplog):
	cur.fetchone.side_effect = [("person",), (DAY,)]
	with caplog.at_level("DEBUG"):
		result = repo.register_paid_invitation("1", MEMO, "100", AUDIT)

	assert result == {"discord_id": "1", "created": True, "assigned_at": DAY.isoformat(), "assigned_by": "100"}
	assert _logs(cur) == [("paid_invitation", "1", "create", None, {"note": MEMO})]
	cur.connection_mock.commit.assert_called_once()
	assert MEMO not in caplog.text


def test_register_does_not_overwrite_an_existing_record(cur):
	cur.fetchone.side_effect = [("person",), None]
	with pytest.raises(PaymentRecordError) as error:
		repo.register_paid_invitation("1", MEMO, "200", AUDIT)
	assert error.value.code == "already_recorded"
	assert _logs(cur) == []
	cur.connection_mock.commit.assert_not_called()


@pytest.mark.parametrize("recorded_by", ["100", "sub-a"])
def test_recorder_can_cancel_with_reason(cur, caplog, recorded_by):
	cur.fetchone.side_effect = [("pay", MEMO, recorded_by, DAY), None]
	with caplog.at_level("DEBUG"):
		repo.cancel_paid_invitation("1", REASON, {"100", "sub-a"}, AUDIT)

	assert _voided(cur) == [("100", REASON, "pay")]
	before = {"payment_id": "pay", "note": MEMO, "assigned_by": recorded_by, "assigned_at": DAY.isoformat()}
	assert _logs(cur) == [("paid_invitation", "1", "delete", before, {"reason": REASON})]
	assert MEMO not in caplog.text and REASON not in caplog.text


@pytest.mark.parametrize(
	("rows", "code"),
	[
		([None], "not_recorded"),
		([("pay", MEMO, "200", DAY)], "not_recorder"),
		([("pay", MEMO, None, DAY)], "not_recorder"),
		([("pay", MEMO, "100", DAY), (1,)], "already_joined"),
	],
)
def test_cancel_is_rejected(cur, rows, code):
	cur.fetchone.side_effect = rows
	with pytest.raises(PaymentRecordError) as error:
		repo.cancel_paid_invitation("1", REASON, {"100"}, AUDIT)
	assert error.value.code == code
	assert _voided(cur) == []
	assert _logs(cur) == []


def test_history_returns_note_and_reason(cur):
	cur.fetchone.return_value = None
	cur.fetchall.return_value = [
		(None, "100", DAY + timedelta(days=2), "admin", None, None, None),
		(MEMO, "200", DAY, None, DAY + timedelta(days=1), REASON, "admin"),
	]
	result = repo.get_paid_invitation_history("1", {"100"})
	assert result["can_cancel"] is True
	assert [(h["action"], h["note"], h["reason"], h["actor_name"]) for h in result["history"]] == [
		("recorded", None, None, "admin"),
		("canceled", MEMO, REASON, "admin"),
		("recorded", MEMO, None, None),
	]


@pytest.mark.parametrize(
	("rows", "joined"),
	[
		([], None),
		([(MEMO, "200", DAY, None, None, None, None)], None),
		([(MEMO, "100", DAY, None, DAY, REASON, None)], None),
		([(MEMO, "100", DAY, None, None, None, None)], (1,)),
	],
	ids=["no record", "other recorder", "already canceled", "already joined"],
)
def test_history_tells_when_cancel_is_not_allowed(cur, rows, joined):
	cur.fetchone.return_value = joined
	cur.fetchall.return_value = rows
	assert repo.get_paid_invitation_history("1", {"100"})["can_cancel"] is False


@pytest.fixture
def client():
	def login(role):
		main.app.dependency_overrides[get_current_principal] = lambda: {"sub": "sub-a", "discord_id": "100", "app_role": role}
		return TestClient(main.app)

	yield login
	main.app.dependency_overrides.clear()


def _cancel(client, reason=REASON):
	return client.post("/api/v1/members/paid_invitation/cancel", json={"discord_id": "1", "reason": reason})


def test_cancel_api_passes_trimmed_reason_and_actor(client, monkeypatch):
	cancel = MagicMock()
	monkeypatch.setattr(members_api, "cancel_paid_invitation", cancel)
	assert _cancel(client("admin"), f"  {REASON} ").json() == {"ok": True}
	discord_id, reason, actor_ids, audit = cancel.call_args.args
	assert (discord_id, reason, actor_ids, audit.operation) == ("1", REASON, {"100", "sub-a"}, "payment_cancel")


@pytest.mark.parametrize("reason", ["", "   ", "　", "a" * 501])
def test_cancel_api_requires_reason(client, monkeypatch, reason):
	cancel = MagicMock()
	monkeypatch.setattr(members_api, "cancel_paid_invitation", cancel)
	assert _cancel(client("admin"), reason).status_code == 422
	cancel.assert_not_called()


@pytest.mark.parametrize(
	("code", "status"), [("not_recorded", 404), ("not_recorder", 403), ("already_joined", 409)]
)
def test_cancel_api_returns_reason_code(client, monkeypatch, code, status):
	monkeypatch.setattr(members_api, "cancel_paid_invitation", MagicMock(side_effect=PaymentRecordError(code)))
	response = _cancel(client("admin"))
	assert (response.status_code, response.json()["detail"]["code"]) == (status, code)


def test_unexpected_errors_do_not_leak_free_text(client, monkeypatch, caplog):
	error = MagicMock(side_effect=RuntimeError(f"{MEMO} {REASON}"))
	for name in ("cancel_paid_invitation", "get_paid_invitation_history"):
		monkeypatch.setattr(members_api, name, error)
	admin = client("admin")
	with caplog.at_level("DEBUG"):
		responses = [_cancel(admin), admin.get("/api/v1/members/paid_invitation/1/history")]
	for response in responses:
		assert response.status_code == 500
		assert MEMO not in response.text and REASON not in response.text
	assert MEMO not in caplog.text and REASON not in caplog.text


@pytest.mark.parametrize("role", ["none", "pre_member", "member", "sub_user", "obog"])
def test_only_admin_can_cancel_and_read_history(client, role):
	user = client(role)
	assert _cancel(user).status_code == 403
	assert user.get("/api/v1/members/paid_invitation/1/history").status_code == 403
