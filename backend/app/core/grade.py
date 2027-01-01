"""役割: 学生番号からの学年の計算（#350）

学生番号の先頭の文字で課程、4〜5 文字目で入学年度（西暦の下 2 桁）が分かる（大学の付番規則）。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))

# 学生番号の先頭の文字 -> その課程の最終学年（1: 学部、3: 修士・博士前期、4: 博士・博士後期）
_MAX_GRADE_BY_COURSE: dict[str, int] = {"1": 4, "3": 2, "4": 3}

# 課程が分からない学生番号（古い形式、2・S で始まる番号）で選べる学年の上限
MAX_GRADE = 4


def max_grade(student_number: str) -> int:
	"""学生番号の課程で選べる学年の上限を返す。課程が分からなければ MAX_GRADE を返す。"""
	number = student_number.strip()
	return _MAX_GRADE_BY_COURSE.get(number[:1], MAX_GRADE) if len(number) == 8 else MAX_GRADE


def academic_year(now: datetime | None = None) -> int:
	"""日本時間で 4 月に始まる年度を返す。"""
	current = (now or datetime.now(JST)).astimezone(JST)
	return current.year if current.month >= 4 else current.year - 1


def _entrance_year(student_number: str) -> int | None:
	"""学生番号の入学年度を返す。課程か入学年度が分からない番号では None を返す。"""
	number = student_number.strip()
	entrance = number[3:5]
	if len(number) != 8 or number[0] not in _MAX_GRADE_BY_COURSE or not (entrance.isascii() and entrance.isdigit()):
		return None
	return 2000 + int(entrance)


def is_before_entrance(student_number: str, now: datetime | None = None) -> bool:
	"""入学年度がまだ始まっていない学生番号か。入学年度が分からない番号では False を返す。"""
	entrance = _entrance_year(student_number)
	return entrance is not None and entrance > academic_year(now)


def calculate_grade(student_number: str, now: datetime | None = None) -> int | None:
	"""学生番号から今の学年を計算する。計算できない番号や、課程の学年の範囲を外れる場合は None を返す。"""
	entrance = _entrance_year(student_number)
	if entrance is None:
		return None
	grade = academic_year(now) - entrance + 1
	return grade if 1 <= grade <= max_grade(student_number) else None


def graduation_year(student_number: str) -> int | None:
	"""標準の年数で卒業・修了する年（3 月）を返す。課程か入学年度が分からない番号では None を返す。"""
	entrance = _entrance_year(student_number)
	return entrance + max_grade(student_number) if entrance is not None else None


# 仮入会フォーム（在学生向け）が作る大学メール。先頭の 1 文字は学生番号の先頭を置き換えたもの（student.py の _generate_student_email）
_STUDENT_EMAIL = re.compile(r"([abcds])([a-z0-9]{7})@aoyama\.ac\.jp")
_STUDENT_NUMBER_HEAD = {"a": "1", "b": "2", "c": "3", "d": "4", "s": "S"}


def student_number_from_email(email: str | None, form_type: str | None) -> str | None:
	"""在学生向けフォームの大学メールから学生番号を求める。ほかの区分や、形式が違うメールは None"""
	if form_type != "aoyama-student":
		return None
	match = _STUDENT_EMAIL.fullmatch((email or "").strip().lower())
	return _STUDENT_NUMBER_HEAD[match[1]] + match[2].upper() if match else None
