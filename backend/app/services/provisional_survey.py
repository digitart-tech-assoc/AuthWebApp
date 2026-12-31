"""役割: 仮入会の申請（join_requests.metadata）に入るアンケートの回答と流入元パラメータを検証する（#309）

形や値が不正なものは捨て、申請自体は通す。選択肢は Frontend の
frontend/src/app/join/_components/provisionalSurvey.ts と同じ内容にする（文言を変えるときは版を上げる）。
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any

logger = logging.getLogger(__name__)

SURVEY_VERSION = "2027-v1"
OTHER = "その他"
OTHER_MAX_LENGTH = 200
SRC_PATTERN = re.compile(r"^[a-z0-9_]{1,64}$")
TEXT_MAX_LENGTH = 100
# 合成絵文字（例: 🙇‍♂️）をつなぐゼロ幅接合子。カテゴリは Cf だが、記入として正当なので許す
ZERO_WIDTH_JOINER = "\u200d"

_COMMON_CHANNELS = (
	"対面の新歓・ビラ・体験会",
	"サークル公式SNS（X・Instagram）",
	"Web検索・生成AI（ChatGPT等）",
	"大学HP・アプリ・教員・ガイダンス",
	"先輩・友人からの紹介",
)
UNDECIDED_FIELD = "まだ決めていない"

CIRCLE_SEARCH_OPTIONS = frozenset((*_COMMON_CHANNELS, "サークルまとめアカウント（Instagram等）", OTHER))
DIGITART_FIRST_OPTIONS = frozenset((*_COMMON_CHANNELS, "他団体のコラボ・紹介", OTHER))
JOIN_REASON_OPTIONS = frozenset(
	(
		"未経験から始められそう",
		"先輩に相談できそう・授業とつながる",
		"実際に作品を作れそう",
		"コード以外（デザイン・企画）でも関われそう",
		"新拠点（青山）の立ち上げに関われそう",
		"就活・キャリアに活かせそう",
		OTHER,
	)
)
JOIN_REASON_MAX = 2
INTERESTED_FIELD_OPTIONS = frozenset(
	(
		"ゲーム開発",
		"Webアプリ開発",
		"AI・データサイエンス",
		"3D・デザイン・サウンド",
		"企画・運営・広報",
		UNDECIDED_FIELD,
		OTHER,
	)
)

# (回答の項目, 「その他」の記入の項目)
_ANSWER_KEYS = (
	("circle_search_channels", "circle_search_other"),
	("digitart_first_channel", "digitart_first_channel_other"),
	("join_reasons", "join_reasons_other"),
	("interested_fields", "interested_fields_other"),
)
_SURVEY_KEYS = frozenset({"version", "skipped", *(key for pair in _ANSWER_KEYS for key in pair)})


class _InvalidSurvey(ValueError):
	pass


def _choices(value: Any, allowed: frozenset[str], *, max_count: int | None = None) -> list[str] | None:
	if value is None:
		return None
	if not isinstance(value, list) or not value:
		raise _InvalidSurvey("choices must be a non-empty list or null")
	if any(not isinstance(item, str) or item not in allowed for item in value):
		raise _InvalidSurvey("unknown choice")
	if len(set(value)) != len(value):
		raise _InvalidSurvey("duplicated choice")
	if max_count is not None and len(value) > max_count:
		raise _InvalidSurvey("too many choices")
	return list(value)


def _single(value: Any, allowed: frozenset[str]) -> str | None:
	if value is None:
		return None
	if not isinstance(value, str) or value not in allowed:
		raise _InvalidSurvey("unknown choice")
	return value


def has_invalid_chars(text: str, allowed: str = "") -> bool:
	"""制御文字・書式文字など（カテゴリ C）を含むか。ゼロ幅接合子と allowed の文字は除く"""
	return any(
		unicodedata.category(ch).startswith("C") and ch != ZERO_WIDTH_JOINER and ch not in allowed for ch in text
	)


def _other(value: Any, selected: list[str] | str | None) -> str | None:
	if value is None:
		return None
	if not isinstance(value, str):
		raise _InvalidSurvey("other must be a string or null")
	text = value.strip()
	if not text or len(text) > OTHER_MAX_LENGTH:
		raise _InvalidSurvey("other has invalid length")
	if has_invalid_chars(text):
		raise _InvalidSurvey("other contains invalid characters")
	chosen = selected if isinstance(selected, list) else [selected] if selected else []
	if OTHER not in chosen:
		raise _InvalidSurvey("other is given without choosing the other option")
	return text


def validate_survey(value: Any) -> dict[str, Any]:
	"""アンケートの回答を検証し、保存する形にして返す。不正なら _InvalidSurvey を送出する"""
	if not isinstance(value, dict) or set(value) != _SURVEY_KEYS:
		raise _InvalidSurvey("unexpected keys")
	if value["version"] != SURVEY_VERSION:
		raise _InvalidSurvey("unknown version")
	skipped = value["skipped"]
	if not isinstance(skipped, bool):
		raise _InvalidSurvey("skipped must be a boolean")

	if skipped:
		if any(value[key] is not None for pair in _ANSWER_KEYS for key in pair):
			raise _InvalidSurvey("answers are given although skipped")
		return {"version": SURVEY_VERSION, "skipped": True, **{key: None for pair in _ANSWER_KEYS for key in pair}}

	circle = _choices(value["circle_search_channels"], CIRCLE_SEARCH_OPTIONS)
	first = _single(value["digitart_first_channel"], DIGITART_FIRST_OPTIONS)
	reasons = _choices(value["join_reasons"], JOIN_REASON_OPTIONS, max_count=JOIN_REASON_MAX)
	fields = _choices(value["interested_fields"], INTERESTED_FIELD_OPTIONS)
	if fields and UNDECIDED_FIELD in fields and len(fields) > 1:
		raise _InvalidSurvey("undecided is chosen with other fields")

	return {
		"version": SURVEY_VERSION,
		"skipped": False,
		"circle_search_channels": circle,
		"circle_search_other": _other(value["circle_search_other"], circle),
		"digitart_first_channel": first,
		"digitart_first_channel_other": _other(value["digitart_first_channel_other"], first),
		"join_reasons": reasons,
		"join_reasons_other": _other(value["join_reasons_other"], reasons),
		"interested_fields": fields,
		"interested_fields_other": _other(value["interested_fields_other"], fields),
	}


def sanitize_join_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
	"""metadata の survey・src・student_id・department を検証する。不正なものはその項目だけを捨て、ほかの項目はそのまま返す"""
	if metadata is None:
		return None
	result = dict(metadata)

	if "survey" in result:
		try:
			result["survey"] = validate_survey(result["survey"])
		except _InvalidSurvey as exc:
			# 回答の内容は個人に結びつくため出さず、理由だけを出す
			logger.warning("Dropped invalid survey in join metadata: reason=%s", exc)
			del result["survey"]

	if "src" in result:
		src = result["src"]
		if not isinstance(src, str) or not SRC_PATTERN.fullmatch(src):
			logger.warning("Dropped invalid src in join metadata")
			del result["src"]

	# 列に入れるため、文字列でない値と、DB に保存できない制御文字を除く（#366）
	for key in ("student_id", "department"):
		value = result.get(key)
		if value is not None and (not isinstance(value, str) or len(value) > TEXT_MAX_LENGTH or has_invalid_chars(value)):
			logger.warning("Dropped invalid %s in join metadata", key)
			del result[key]

	return result
