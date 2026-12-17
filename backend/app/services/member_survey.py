"""役割: 本入会アンケート（版 2027-v1）の回答の検証と、仮入会の申請との照合（#310）

設問と選択肢は Frontend の frontend/src/app/join/_components/memberSurvey.ts と同じ内容にする
（文言を変えるときは版を上げる）。補完の設問（探索手段・最初に知ったきっかけ）は、仮入会の
アンケート（app/services/provisional_survey.py）と同じキー・同じ選択肢を使う。
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Literal

from app.services.provisional_survey import (
	CIRCLE_SEARCH_OPTIONS,
	DIGITART_FIRST_OPTIONS,
	OTHER,
	_choices,
	_InvalidSurvey,
	_other,
	_single,
)

MEMBER_SURVEY_VERSION = "2027-v1"
FEEDBACK_MAX_LENGTH = 1000

DECISION_REASON_OPTIONS = frozenset(
	(
		"体験会・講座が楽しかった／学べた",
		"先輩やメンバーの雰囲気が良かった",
		"作りたいもの・学びたい分野に合った",
		"同じ学部・興味の仲間がいた",
		"活動ペースや場所が通いやすかった",
		"運営・立ち上げに関わってみたくなった",
		OTHER,
	)
)
DECISION_REASON_MAX = 2
# 2026 年度と同じ文言（年度をまたいで比べるため）
MOTIVATION_OPTIONS = frozenset(
	(
		"スキルアップ・学習",
		"同じ興味を持つメンバーとの交流",
		"プロジェクト・作品制作",
		"将来のキャリアに活かしたい",
		"趣味として楽しみたい",
		OTHER,
	)
)
# 集計にだけ使い、個別には声をかけない
ENGAGEMENT_OPTIONS = frozenset(
	(
		"企画や運営（青山支部の立ち上げ等）にも関わりたい",
		"チーム制作のリーダーや発表に挑戦したい",
		"まずは自分のペースで学習・制作したい",
		"まだわからない",
	)
)

ANSWER_KEYS = frozenset(
	{
		"decision_reasons",
		"decision_reasons_other",
		"motivations",
		"motivations_other",
		"engagement_preference",
		"circle_search_channels",
		"circle_search_other",
		"digitart_first_channel",
		"digitart_first_channel_other",
		"feedback",
	}
)

MatchMethod = Literal["email", "name_department", "none"]


class InvalidMemberSurveyError(ValueError):
	"""回答の形や値が不正"""


def _feedback(value: Any) -> str | None:
	if value is None:
		return None
	if not isinstance(value, str):
		raise _InvalidSurvey("feedback must be a string or null")
	text = value.strip()
	if not text:
		return None
	if len(text) > FEEDBACK_MAX_LENGTH:
		raise _InvalidSurvey("feedback is too long")
	# 自由記述なので改行とタブは許す
	if any(unicodedata.category(ch).startswith("C") and ch not in "\n\t" for ch in text):
		raise _InvalidSurvey("feedback contains invalid characters")
	return text


def validate_member_answers(value: Any) -> dict[str, Any]:
	"""回答を検証し、保存する形にして返す。答えなかった設問は null。不正なら InvalidMemberSurveyError"""
	try:
		if not isinstance(value, dict) or set(value) != ANSWER_KEYS:
			raise _InvalidSurvey("unexpected keys")
		reasons = _choices(value["decision_reasons"], DECISION_REASON_OPTIONS, max_count=DECISION_REASON_MAX)
		motivations = _choices(value["motivations"], MOTIVATION_OPTIONS)
		engagement = _single(value["engagement_preference"], ENGAGEMENT_OPTIONS)
		circle = _choices(value["circle_search_channels"], CIRCLE_SEARCH_OPTIONS)
		first = _single(value["digitart_first_channel"], DIGITART_FIRST_OPTIONS)
		return {
			"decision_reasons": reasons,
			"decision_reasons_other": _other(value["decision_reasons_other"], reasons),
			"motivations": motivations,
			"motivations_other": _other(value["motivations_other"], motivations),
			"engagement_preference": engagement,
			"circle_search_channels": circle,
			"circle_search_other": _other(value["circle_search_other"], circle),
			"digitart_first_channel": first,
			"digitart_first_channel_other": _other(value["digitart_first_channel_other"], first),
			"feedback": _feedback(value["feedback"]),
		}
	except _InvalidSurvey as exc:
		raise InvalidMemberSurveyError(str(exc)) from exc


# ============================================================================
# 仮入会の申請との照合
# ============================================================================


@dataclass(frozen=True)
class MatchResult:
	join_request_id: str | None
	method: MatchMethod
	# 補完の設問（探索手段・最初に知ったきっかけ）を表示するか
	needs_channel_questions: bool


NO_MATCH = MatchResult(join_request_id=None, method="none", needs_channel_questions=True)


def normalize_name(name: str) -> str:
	"""照合用に氏名を正規化する（NFKC で全角・半角をそろえ、空白をすべて除く）"""
	return "".join(ch for ch in unicodedata.normalize("NFKC", name) if not ch.isspace())


def _has_provisional_answers(metadata: Any) -> bool:
	"""仮入会のアンケートに答えている（スキップしていない）か"""
	if not isinstance(metadata, dict):
		return False
	survey = metadata.get("survey")
	return isinstance(survey, dict) and survey.get("skipped") is False


def match_provisional_request(
	*,
	aoyama_email: str,
	name: str,
	department: str,
	find_by_email: Callable[[str], dict[str, Any] | None],
	find_prospective_by_department: Callable[[str], list[dict[str, Any]]],
) -> MatchResult:
	"""本入会の申請者に対応する仮入会の申請を探す。

	1. 大学メールが一致する申請（フォームの種類は問わない）
	2. 氏名（正規化したもの）と学部学科が一致する入学予定者の申請。複数あれば誤って紐づけないよう照合しない
	"""
	found = find_by_email(aoyama_email)
	if found is not None:
		return MatchResult(found["id"], "email", not _has_provisional_answers(found.get("metadata")))

	target = normalize_name(name)
	if not target or not department:
		return NO_MATCH
	candidates = [row for row in find_prospective_by_department(department) if normalize_name(row.get("name") or "") == target]
	if len(candidates) != 1:
		return NO_MATCH
	found = candidates[0]
	return MatchResult(found["id"], "name_department", not _has_provisional_answers(found.get("metadata")))
