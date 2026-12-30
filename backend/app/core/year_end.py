"""役割: 3 月の進級・卒業の確認（#353）で使う、対象者の区分と期間の判定"""

from __future__ import annotations

from datetime import date, datetime

from app.core.grade import JST, academic_year, max_grade
from app.core.profile_roles import grade_role_key

KIND_GRADUATING = "graduating"  # 卒業の対象（学部 4 年・修士 2 年）。Discord のボタンで回答する
KIND_CONTINUING = "continuing"  # 次の学年がある人。届け出がなければ学年を 1 つ上げる
KIND_REVIEW = "review"  # 学年が分からない人と博士課程の最終学年。自動では変えず、管理者が確認する

GRADUATING_KEYS = frozenset({"B4", "M2"})

# 開始できる月と、締め切りにできる最後の日（どちらも仮の値）
START_MONTHS = (2, 3)
LAST_CLOSING_MONTH_DAY = (4, 30)


def classify(student_number: str | None, grade: int | None) -> str:
	"""学生番号の課程と今の学年から、対象者の区分を決める。"""
	key = grade_role_key(student_number or "", grade)
	if key is None:
		return KIND_REVIEW
	if key in GRADUATING_KEYS:
		return KIND_GRADUATING
	return KIND_CONTINUING if grade < max_grade(student_number) else KIND_REVIEW


# 一括反映（#358）で、その人に行うこと
ACTION_OBOG = "obog"  # 会員をやめ、OB/OG にする
ACTION_GRADE_UP = "grade_up"  # 学年を 1 つ上げる
ACTION_KEEP = "keep"  # 変えない
ACTION_MANUAL = "manual"  # 自動では変えず、管理者が確認する
ACTION_APPLIED = "applied"  # 反映済み


def decide_action(
	*,
	kind: str | None,
	answer: str | None,
	student_number: str | None,
	grade_before: int | None,
	grade: int | None,
	is_applied: bool,
) -> str:
	"""会員 1 人について、一括反映で行うことを決める（#353 の表）。"""
	if is_applied:
		return ACTION_APPLIED
	if answer == "graduate":
		return ACTION_OBOG
	if answer in ("graduate_school", "stay"):
		return ACTION_KEEP
	if answer is not None or kind != KIND_CONTINUING:
		return ACTION_MANUAL
	if grade != grade_before:
		# 確認を始めた後に、本人が学年を変えている。二重に上げないよう、そのままにする
		return ACTION_KEEP
	# 学生番号を変えて課程が変わった人などは、上の学年がないことがある
	return ACTION_GRADE_UP if grade is not None and grade < max_grade(student_number or "") else ACTION_MANUAL


def needs_new_student_number(
	*, answer: str | None, student_number: str | None, grade_before: int | None, grade: int | None,
) -> bool:
	"""本学の大学院に進学すると回答した人が、まだ新しい学生番号を登録していないか（#359）。

	登録すると課程と学年が変わるため、卒業の対象のままで学年も変わっていなければ、未登録とみなす。
	"""
	return answer == "graduate_school" and grade == grade_before and classify(student_number, grade) == KIND_GRADUATING


def startable_year(now: datetime | None = None) -> int | None:
	"""今、確認を始められる年度。期間の外なら None"""
	current = (now or datetime.now(JST)).astimezone(JST)
	return academic_year(current) if current.month in START_MONTHS else None


def review_year(now: datetime | None = None) -> int:
	"""確認で扱う年度。締め切りが 4 月になることがあるため、4 月の間は前の年度とする。"""
	current = (now or datetime.now(JST)).astimezone(JST)
	return academic_year(current) - (1 if current.month == LAST_CLOSING_MONTH_DAY[0] else 0)


def is_valid_closing_date(closes_on: date, now: datetime | None = None) -> bool:
	"""締め切りが、今日から 4 月末までに入っているか（startable_year が None でないときに使う）。"""
	today = (now or datetime.now(JST)).astimezone(JST).date()
	return today <= closes_on <= date(today.year, *LAST_CLOSING_MONTH_DAY)


def is_open(closes_on: date | None, now: datetime | None = None) -> bool:
	"""回答を受け付けているか。締め切りの日の終わり（日本時間）まで受け付ける。"""
	return closes_on is not None and (now or datetime.now(JST)).astimezone(JST).date() <= closes_on
