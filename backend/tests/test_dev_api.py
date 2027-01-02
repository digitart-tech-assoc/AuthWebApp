"""開発用ロール切替機能（dev API）のテスト"""
from __future__ import annotations

import itertools
import os
from types import SimpleNamespace
from unittest.mock import patch

import psycopg
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.v1 import dev, student, users
from app.api.v1.dev import ALLOWED_ROLES, _verify_dev_env
from app.core import auth, dev_role_override
from app.db.payment_repository import register_paid_invitation
from tests.test_people import AUDIT, MEMBER, SUB, _add, _save, db, head_url  # noqa: F401  （フィクスチャを含む）


class TestDevEnvVerification:
    """環境変数判定（Fail-Closed / ホワイトリスト方式）のテスト"""

    @pytest.mark.parametrize("env_val", ["development", "dev", "local", "DEVELOPMENT", " DEV "])
    def test_verify_dev_env_allowed(self, env_val: str):
        """許可された開発環境値の場合は例外が発生しない"""
        with patch.dict(os.environ, {"FASTAPI_ENV": env_val}):
            _verify_dev_env()

    @pytest.mark.parametrize("env_val", ["production", "staging", "test", "", "unknown"])
    def test_verify_dev_env_blocked(self, env_val: str):
        """本番環境、未許可値、空文字の場合は 404 が発生する"""
        with patch.dict(os.environ, {"FASTAPI_ENV": env_val}):
            with pytest.raises(HTTPException) as exc_info:
                _verify_dev_env()
            assert exc_info.value.status_code == 404

    def test_verify_dev_env_unset_blocked(self):
        """環境変数自体が未設定の場合も 404 が発生する"""
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(HTTPException) as exc_info:
                _verify_dev_env()
            assert exc_info.value.status_code == 404


PRESETS = [
    ("admin", False), ("member", False), ("pre_member", False), ("pre_member", True),
    ("none", False), ("obog", False), ("sub_user", False),
]


@pytest.fixture(autouse=True)
def _dev_env(monkeypatch):
    monkeypatch.setenv("FASTAPI_ENV", "development")
    monkeypatch.setattr(dev_role_override, "_overrides", {})


def _app(monkeypatch):
    """トークンの文字列をそのまま sub として扱うアプリ。権限は本物の get_current_principal で決める"""
    monkeypatch.setattr(auth, "is_internal_token", lambda token: token == "internal")
    monkeypatch.setattr(auth, "_decode_supabase_token", lambda token: {"sub": token, "app_metadata": {"discord_id": token}})
    app = FastAPI()
    for router in (dev.router, users.router, student.router):
        app.include_router(router)
    client = TestClient(app)

    def call(method, path, sub="1", **kwargs):
        return client.request(method, path, headers={"Authorization": f"Bearer {sub}"}, **kwargs)

    return call


@pytest.fixture
def api(monkeypatch):
    """DB を使わないアプリ。real で、本来の権限と支払い状態を変えられる"""
    real = SimpleNamespace(role="member", is_paid=True)
    monkeypatch.setattr(auth, "upsert_user", lambda user_id, discord_id: {"app_role": real.role, "discord_id": discord_id})
    monkeypatch.setattr(dev, "is_paid_invitation", lambda discord_id: real.is_paid)
    monkeypatch.setattr(dev, "get_snapshot", lambda discord_id: None)
    monkeypatch.setattr(users, "is_paid_invitation", lambda discord_id: real.is_paid)
    monkeypatch.setattr(users, "get_guild_member_info", lambda discord_id: None)
    monkeypatch.setattr(student, "_is_pre_member", lambda discord_id: real.role == "pre_member")
    monkeypatch.setattr(student, "_is_paid_invitation", lambda discord_id: real.is_paid)
    return SimpleNamespace(call=_app(monkeypatch), real=real)


def _switch(call, role, is_paid=False, sub="1"):
    res = call("POST", "/api/v1/dev/switch-role", sub, json={"role": role, "is_paid": is_paid})
    assert res.status_code == 200, res.text
    return res.json()


def _role(call, sub="1"):
    return call("GET", "/api/v1/auth/me", sub).json()["app_role"]


class TestSwitchRole:
    """見かけの権限だけを切り替える（#471）"""

    @pytest.mark.parametrize("role, is_paid", PRESETS)
    def test_apparent_role_changes_only_for_the_user(self, api, role, is_paid):
        api.real.role = "obog" if role != "obog" else "member"
        _switch(api.call, role, is_paid)

        assert _role(api.call) == role
        assert _role(api.call, "2") == api.real.role
        state = api.call("GET", "/api/v1/dev/state").json()
        assert (state["current_role"], state["is_paid"], state["overridden"]) == (role, is_paid, True)
        assert (state["real_role"], state["real_is_paid"]) == (api.real.role, True)

    def test_selecting_real_role_clears_override(self, api):
        """本来の権限を選ぶと上書きが消え、その後に本来の権限が変わればそれに従う"""
        _switch(api.call, "none")
        assert "本来の権限" in _switch(api.call, "member")["message"]

        state = api.call("GET", "/api/v1/dev/state").json()
        assert (state["current_role"], state["is_paid"], state["overridden"]) == ("member", True, False)
        api.real.role = "obog"
        assert _role(api.call) == "obog"

    def test_pre_member_compares_payment_too(self, api):
        api.real.role, api.real.is_paid = "pre_member", False
        _switch(api.call, "pre_member", True)
        assert api.call("GET", "/api/v1/dev/state").json()["overridden"] is True
        _switch(api.call, "pre_member", False)
        assert api.call("GET", "/api/v1/dev/state").json()["overridden"] is False

    def test_admin_check_follows_apparent_role(self, api):
        principal = lambda: auth.get_current_principal("Bearer 1")  # noqa: E731
        with pytest.raises(HTTPException):
            auth.require_admin(principal())
        _switch(api.call, "admin")
        assert auth.require_admin(principal())["real_app_role"] == "member"
        _switch(api.call, "none")
        with pytest.raises(HTTPException):
            auth.require_member(principal())

    def test_eligibility_is_apparent_but_registration_uses_real_data(self, api):
        """入会資格の表示だけが見かけに従い、認証コードの送信は本来の値で断る"""
        _switch(api.call, "pre_member", True)
        assert api.call("POST", "/api/v1/student/validate-eligibility").json()["can_register"] is True
        res = api.call("POST", "/api/v1/student/otp/send", json={"student_number": "A5826001", "name": "見本"})
        assert (res.status_code, res.json()["detail"]) == (403, "入会予定者リストに登録されていません")

        _switch(api.call, "pre_member", False)
        assert api.call("POST", "/api/v1/student/validate-eligibility").json()["is_paid"] is False

    @pytest.mark.parametrize("env_val", ["production", "staging", "", None])
    def test_override_is_ignored_outside_dev(self, api, monkeypatch, env_val):
        """上書きが残っていても、開発環境でなければ使わず、新しく設定もできない"""
        _switch(api.call, "admin")
        monkeypatch.delenv("FASTAPI_ENV") if env_val is None else monkeypatch.setenv("FASTAPI_ENV", env_val)

        assert _role(api.call) == "member"
        assert api.call("POST", "/api/v1/dev/switch-role", json={"role": "admin"}).status_code == 404
        dev_role_override.set_role_override("2", dev_role_override.RoleOverride("admin", False))
        assert "2" not in dev_role_override._overrides

    def test_invalid_requests(self, api):
        assert api.call("POST", "/api/v1/dev/switch-role", json={"role": "owner"}).status_code == 400
        # 内部用のトークンには Discord ID がない
        assert api.call("POST", "/api/v1/dev/switch-role", "internal", json={"role": "none"}).status_code == 400
        assert api.call("GET", "/api/v1/dev/state", "internal").json()["current_role"] == "none"
        assert dev_role_override._overrides == {}
        assert {role for role, _ in PRESETS} == ALLOWED_ROLES


def _dump(url):
    """全テーブルの中身（users はログインのたびに日時が変わるため除く）"""
    with psycopg.connect(url) as conn:
        tables = [row[0] for row in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'users' ORDER BY 1"
        )]
        return {t: conn.execute(f'SELECT t::text FROM "{t}" t ORDER BY 1').fetchall() for t in tables}


@pytest.mark.skipif(not os.getenv("MIGRATION_TEST_DATABASE_URL"), reason="MIGRATION_TEST_DATABASE_URL が未設定")
def test_any_switch_sequence_keeps_db(db, monkeypatch):  # noqa: F811
    """7 種類のどの組み合わせ（42 通り）で往復しても、DB は 1 行も変わらない（#471）"""
    _save({MEMBER: _add("1"), SUB: _add("2")}, {"2": "1"})
    register_paid_invitation("1", None, "999", AUDIT)
    call = _app(monkeypatch)
    assert (_role(call), _role(call, "2")) == ("member", "sub_user")
    before = _dump(db)
    assert before["payments"] and before["memberships"] and before["user_memberships"]

    for sub in ("1", "2"):
        for first, second in itertools.permutations(PRESETS, 2):
            for role, is_paid in (first, second, first):
                _switch(call, role, is_paid, sub)
                assert _role(call, sub) == role
        assert _dump(db) == before
    _switch(call, "member")
    _switch(call, "sub_user", sub="2")
    assert dev_role_override._overrides == {}
    assert (_role(call), _role(call, "2")) == ("member", "sub_user")
