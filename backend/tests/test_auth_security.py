from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.core import auth
from app.core.auth import _extract_verified_discord_id


class TestExtractVerifiedDiscordId:
    def test_extract_from_identities(self):
        claims = {
            "sub": "user-uuid-1",
            "app_metadata": {"provider": "discord"},
            "identities": [
                {"provider": "discord", "id": "123456789012345678"}
            ],
            "user_metadata": {"provider_id": "malicious_fake_id"},
        }
        # identities が最優先され、user_metadata の改ざん値は無視される
        result = _extract_verified_discord_id(claims)
        assert result == "123456789012345678"

    def test_extract_from_discord_provider_metadata(self):
        claims = {
            "sub": "user-uuid-2",
            "app_metadata": {"provider": "discord", "providers": ["discord"]},
            "user_metadata": {"provider_id": "123456789012345678"},
        }
        result = _extract_verified_discord_id(claims)
        assert result == "123456789012345678"

    def test_reject_email_provider_spoofing_user_metadata(self):
        # Email 等でサインアップしたユーザーが user_metadata.provider_id を勝手に改ざんした場合
        claims = {
            "sub": "attacker-uuid",
            "app_metadata": {"provider": "email", "providers": ["email"]},
            "user_metadata": {"provider_id": "victim_admin_discord_id"},
        }
        result = _extract_verified_discord_id(claims)
        assert result is None  # 偽装が遮断されること

    def test_extract_from_app_metadata_discord_id(self):
        claims = {
            "sub": "user-uuid-3",
            "app_metadata": {"provider": "discord", "discord_id": "123456789012345678"},
            "user_metadata": {},
        }
        result = _extract_verified_discord_id(claims)
        assert result == "123456789012345678"

    def test_no_claims(self):
        assert _extract_verified_discord_id({}) is None


# JWT に app_role が入っている場合（ルート / app_metadata / 両方）
JWT_ADMIN_CLAIMS = [
    pytest.param({"app_role": "admin"}, id="root"),
    pytest.param({"app_metadata": {"provider": "discord", "app_role": "admin"}}, id="app_metadata"),
    pytest.param({"app_role": "admin", "app_metadata": {"app_role": "admin"}}, id="both"),
]


class TestPrincipalAppRole:
    """app_role は常に DB から決め、JWT の app_role クレームを使わない（#269）"""

    @pytest.fixture
    def principal_of(self, monkeypatch):
        def _run(claims: dict, upsert_user):
            monkeypatch.setattr(auth, "_decode_supabase_token", lambda token: {"sub": "user-uuid-1", **claims})
            monkeypatch.setattr(auth, "upsert_user", upsert_user)
            return auth.get_current_principal("Bearer dummy-jwt")

        return _run

    @pytest.mark.parametrize("claims", JWT_ADMIN_CLAIMS)
    @pytest.mark.parametrize("db_role", ["member", "none"])
    def test_db_role_wins_over_jwt_claim(self, principal_of, claims, db_role):
        principal = principal_of(claims, lambda **kwargs: {"app_role": db_role, "discord_id": "100"})

        assert principal["app_role"] == db_role
        with pytest.raises(HTTPException) as error:
            auth.require_admin(principal)
        assert error.value.status_code == 403

    def test_db_admin_is_not_lowered_by_jwt_claim(self, principal_of):
        principal = principal_of({"app_role": "member"}, lambda **kwargs: {"app_role": "admin", "discord_id": "100"})

        assert auth.require_admin(principal)["app_role"] == "admin"

    @pytest.mark.parametrize("claims", JWT_ADMIN_CLAIMS)
    def test_db_failure_does_not_fall_back_to_jwt_claim(self, principal_of, claims):
        def _fail(**kwargs):
            raise RuntimeError("db unavailable")

        assert principal_of(claims, _fail)["app_role"] == "none"
