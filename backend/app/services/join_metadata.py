"""役割: 仮入会の再申請で申請内容を合わせる規則（#306）と、申請内容を join_requests の列に分ける処理（#366）

新しい値を優先し、新しい値が空なら古い値を残す。仮入会のアンケート（metadata.survey、#309）は、
設問ごとに「回答」と「その他の記入」を 1 組として合わせる（組をばらすと、「その他」を選んでいないのに
記入だけが残る、といった不整合が起きるため）。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

# 認証済みの申請への再申請で、認証に成功するまで新しい申請内容を置いておく列。
# #366 より前は metadata の同じ名前のキーに置いていた
PENDING_APPLICATION_KEY = "pending_application"
# 申請内容のうち、metadata ではなく同じ名前の列に入れる項目
COLUMN_KEYS = ("student_id", "department", "src")

# 仮入会のアンケートの（回答, その他の記入）の組。#309 の app/services/provisional_survey.py と同じキー
SURVEY_ANSWER_PAIRS = (
	("circle_search_channels", "circle_search_other"),
	("digitart_first_channel", "digitart_first_channel_other"),
	("join_reasons", "join_reasons_other"),
	("interested_fields", "interested_fields_other"),
)


def _is_empty(value: Any) -> bool:
	return value is None or value == "" or value == [] or value == {}


def _answered(survey: Any) -> bool:
	"""アンケートに答えている（スキップしていない）か"""
	return isinstance(survey, dict) and survey.get("skipped") is False


def merge_survey(old: Any, new: Any) -> Any:
	"""アンケートを合わせる。新しい方が空・スキップなら古い方を残し、答えた設問は新しい方を使う"""
	if not _answered(new):
		# 新しい方は空かスキップ。古い方があれば残す
		return old if old is not None else new
	if not _answered(old) or old.get("version") != new.get("version"):
		# 古い方が空・スキップ、または設問の版が違えば、新しい方をそのまま使う
		return new

	merged = dict(new)
	for answer_key, other_key in SURVEY_ANSWER_PAIRS:
		if _is_empty(new.get(answer_key)):
			merged[answer_key] = old.get(answer_key)
			merged[other_key] = old.get(other_key)
	return merged


def merge_join_metadata(old: dict[str, Any] | None, new: dict[str, Any] | None) -> dict[str, Any]:
	"""申請内容を合わせる。新しい値を優先し、新しい値が空なら古い値を残す"""
	result = dict(old or {})
	result.pop(PENDING_APPLICATION_KEY, None)
	for key, value in (new or {}).items():
		if key == PENDING_APPLICATION_KEY:
			continue
		if key == "survey":
			result[key] = merge_survey(result.get(key), value)
		elif not _is_empty(value):
			result[key] = value
	return result


def to_application(metadata: Any, columns: Iterable[str | None]) -> dict[str, Any]:
	"""metadata と列（COLUMN_KEYS の順）から、1 つの申請内容を作る。古いコードが metadata に入れた値も読む"""
	result = dict(metadata) if isinstance(metadata, dict) else {}
	result.pop(PENDING_APPLICATION_KEY, None)
	result.update({key: value for key, value in zip(COLUMN_KEYS, columns, strict=True) if value is not None})
	return result


def split_application(application: dict[str, Any] | None) -> tuple[dict[str, Any], tuple[str | None, ...]]:
	"""申請内容を、metadata に入れる値と、列（COLUMN_KEYS の順）に入れる値に分ける"""
	metadata = dict(application or {})
	metadata.pop(PENDING_APPLICATION_KEY, None)
	return metadata, tuple(metadata.pop(key, None) or None for key in COLUMN_KEYS)
