"""pytest conftest — テスト用の共通フィクスチャ"""

import sys
import os

# backend ディレクトリをパスに追加
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from app.api.v1 import contact, join, roles, student, sub_accounts


@pytest.fixture(autouse=True)
def reset_rate_limiters():
	"""レート制限のカウントはモジュール変数に残るため、テストごとに消す"""
	limiters = [
		student._otp_send_limiter, join._request_limiter, join._relaxed_request_limiter, contact._contact_limiter,
		roles._self_create_limiter, student._otp_verify_limiter,
		join._verify_limiter, join._relaxed_verify_limiter, join._verify_per_request_limiter,
		sub_accounts._invite_limiter, sub_accounts._use_limiter,
		join._discord_limiter,
	]
	for limiter in limiters:
		limiter.reset()
	yield
	for limiter in limiters:
		limiter.reset()


@pytest.fixture(autouse=True)
def reset_bot_role_control_cache():
	"""Bot が操作できるロールの範囲もモジュール変数に残るため、テストごとに消す"""
	roles.clear_bot_role_control_cache()
	yield
	roles.clear_bot_role_control_cache()
