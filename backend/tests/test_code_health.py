"""非推奨 API の使用や型ヒントの import 漏れがないことのテスト（#150）"""

import inspect
import typing
import warnings

import pytest
from pydantic.warnings import PydanticDeprecatedSince20

from app.api.v1 import roles as roles_api
from app.api.v1 import survey as survey_api
from app.services.member_survey import ANSWER_KEYS


@pytest.mark.asyncio
async def test_survey_payload_is_built_without_deprecated_dict(monkeypatch):
	saved_payloads = []
	monkeypatch.setattr(survey_api.repository, "get_student_profile", lambda discord_id: None)
	monkeypatch.setattr(survey_api.repository, "find_join_request_by_email", lambda email: None)
	monkeypatch.setattr(survey_api.repository, "find_prospective_join_requests_by_department", lambda department: [])
	monkeypatch.setattr(
		survey_api.repository,
		"save_member_survey_response",
		lambda profile_id, student_number, join_request_id, **kwargs: saved_payloads.append(kwargs["answers"])
		or {"id": 1, "created_at": None},
	)
	answers = dict.fromkeys(ANSWER_KEYS)
	answers["motivations"] = ["スキルアップ・学習"]
	request = survey_api.SurveyRequest(
		version="2027-v1", student_number="10000000", name="見本 太郎", department="見本学部 見本学科", answers=answers
	)

	with warnings.catch_warnings():
		warnings.simplefilter("error", PydanticDeprecatedSince20)
		await survey_api.submit_survey(request, principal={"discord_id": "test-discord-id"})

	assert saved_payloads == [answers]


def test_roles_module_type_hints_are_resolvable():
	# from __future__ import annotations のため、import 漏れは注釈を評価したときに初めて NameError になる
	for name, func in inspect.getmembers(roles_api, inspect.isfunction):
		if func.__module__ == roles_api.__name__:
			typing.get_type_hints(func)
