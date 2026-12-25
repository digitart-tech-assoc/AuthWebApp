"""役割: 学生プロフィールの内容と Discord ロールの対応（#351・#352）

学部学科の対応はロール名で持ち、ロール ID は DB の「学部学科」カテゴリから引く（app/db/profile_role_repository.py）。
push がロールを作り直して ID が変わっても、対応を直さずに済む。
対応に含まれ、かつカテゴリにあるロールだけを操作し、ほかのロールには触れない。

学年の対応は環境変数の JSON（ロール ID）で指定する。環境変数はテストや設定変更に追従できるよう、呼び出しのたびに読む。
"""

from __future__ import annotations

import json
import logging
import os
from collections import defaultdict
from typing import Iterable, NamedTuple

logger = logging.getLogger(__name__)

# ロールを探すカテゴリの名前。予約カテゴリ（app.core.config.RESTRICTED_CATEGORY_NAMES）のため、一般メンバーはロールを作れない
DEPARTMENT_CATEGORY_NAME = "学部学科"

# 画面の学部学科名（frontend/src/lib/validation.ts の ALL_DEPARTMENTS）-> 管理画面のロール名。
# キーは「学部 学科」または「学部」。「学部 学科」の行を優先する。
# 学科ごとのロールに分けるときは、学科の行を足す。「学部」の行は、一括反映（sync_profile_roles）が終わるまで残す
# （先に消すと外す対象から漏れ、古い学部のロールが残る）
DEPARTMENT_ROLE_NAMES: dict[str, str] = {
	"文学部": "文学部",
	"経済学部": "経済学部",
	"法学部": "法学部",
	"経営学部": "経営学部",
	"国際政治経済学部": "国際政治経済学部",
	"総合文化政策学部": "総合文化政策学部",
	"教育人間科学部": "教育人間科学部",
	"理工学部 物理化学科": "理工-物理化学",
	"理工学部 数理サイエンス学科": "理工-数理サイエンス",
	"理工学部 化学・生命科学科": "理工-化学・生命科学",
	"理工学部 電気電子工学科": "理工-電気電子",
	"理工学部 機械創造工学科": "理工-機械創造工",
	"理工学部 経営システム工学科": "理工-経営システム",
	"理工学部 情報テクノロジー学科": "理工-情報テクノロジー",
	"社会情報学部": "社会情報学部",
	"地球社会共生学部": "地球社会共生学部",
	"コミュニティ人間科学部": "コミュニティ人間科学部",
}

# {"B1": "<ロール ID>", "M2": ["<院生のロール ID>", "<M2 のロール ID>"], ...}。キーは grade_role_key を参照
GRADE_ROLE_IDS_ENV = "GRADE_ROLE_IDS"

# 学生番号の先頭の文字 -> 学年のキーの先頭（学部・修士・博士）
_COURSE_PREFIXES = {"1": "B", "3": "M", "4": "D"}


class RolePlan(NamedTuple):
	"""1 種類の項目（学部学科など）で操作するロール。managed のうち、desired だけを付け、残りを外す。"""

	managed: frozenset[str]
	desired: frozenset[str]


class ResolvedRoles(NamedTuple):
	"""対応にあるロール名を、カテゴリのロールから引いた結果"""

	role_ids: dict[str, str]
	"""ロール名 -> ロール ID（1 つに決まったものだけ）"""
	unresolved: tuple[str, ...]
	"""カテゴリにないか、同じ名前のロールが複数あるロール名"""


def resolve_roles(category: str, names: Iterable[str], category_roles: Iterable[tuple[str, str]]) -> ResolvedRoles:
	"""対応にあるロール名を、カテゴリのロール (ロール ID, ロール名) から引く。1 つに決まらない名前は警告ログに出す。"""
	ids_by_name: defaultdict[str, list[str]] = defaultdict(list)
	for role_id, name in category_roles:
		ids_by_name[name].append(role_id)
	unique_names = sorted(set(names))
	missing = [name for name in unique_names if name not in ids_by_name]
	duplicated = [name for name in unique_names if len(ids_by_name.get(name, ())) > 1]
	if missing or duplicated:
		logger.warning(
			"profile roles: some roles in category %s are not changed (missing: %s, duplicated: %s)",
			category, missing, duplicated,
		)
	role_ids = {name: ids_by_name[name][0] for name in unique_names if len(ids_by_name.get(name, ())) == 1}
	return ResolvedRoles(role_ids, tuple(missing + duplicated))


def department_role_name(department: str) -> str | None:
	"""学部学科のロール名を返す。「学部 学科」の行がなければ「学部」（最初の空白より前）の行で引く。どちらもなければ None。"""
	words = department.split()
	return DEPARTMENT_ROLE_NAMES.get(" ".join(words)) or (DEPARTMENT_ROLE_NAMES.get(words[0]) if words else None)


def department_role_plan(department: str, roles: ResolvedRoles) -> RolePlan | None:
	"""学部学科のロールの付け外しを返す。対応にない学部学科（手入力など）では、どのロールも付けない。

	付けるロールが 1 つに決まらないときは None（今のロールを変えない）。管理画面でロール名を変えたときに、
	今のロールまで外さないため。
	"""
	name = department_role_name(department)
	if not roles.role_ids or (name is not None and name not in roles.role_ids):
		return None
	desired = frozenset() if name is None else frozenset({roles.role_ids[name]})
	return RolePlan(frozenset(roles.role_ids.values()), desired)


def _load_role_map(env_var: str) -> dict[str, tuple[str, ...]]:
	"""環境変数の JSON（値はロール ID、またはその配列）を読む。未設定や形式の誤りでは空の辞書を返す。"""
	raw = os.getenv(env_var, "").strip()
	if not raw:
		return {}
	try:
		parsed = json.loads(raw)
		role_map = {
			key: tuple(value) if isinstance(value, list) else (value,)
			for key, value in parsed.items()
		}
	except (ValueError, AttributeError):
		role_map = None
	if role_map is None or not all(
		isinstance(role_id, str) and role_id.isascii() and role_id.isdigit()
		for role_ids in role_map.values() for role_id in role_ids
	):
		# 一部だけ使うと、読めなかったロールを外し損ねるため、全体を使わない
		logger.error("%s is not a valid JSON object of role IDs; these roles are not changed", env_var)
		return {}
	return role_map


def _role_plan(env_var: str, key: str) -> RolePlan | None:
	role_map = _load_role_map(env_var)
	if not role_map:
		return None
	managed = frozenset(role_id for role_ids in role_map.values() for role_id in role_ids)
	return RolePlan(managed, frozenset(role_map.get(key, ())))


def grade_role_key(student_number: str, grade: int | None) -> str | None:
	"""学年のロールの対応のキー（学部 3 年なら "B3"、修士 1 年なら "M1"）。学年が空欄か、課程が分からなければ None。"""
	prefix = _COURSE_PREFIXES.get(student_number.strip()[:1])
	return None if grade is None or prefix is None else f"{prefix}{grade}"


def grade_only_role_ids(keys: frozenset[str]) -> list[str]:
	"""keys の学年だけに付くロールを返す。ほかの学年にも付くロール（院生など）は除く。

	付くロールがない学年が 1 つでもあれば、空のリストを返す（その学年にだけ知らせ損ねないため）。
	"""
	role_map = _load_role_map(GRADE_ROLE_IDS_ENV)
	shared = {role_id for key, role_ids in role_map.items() if key not in keys for role_id in role_ids}
	own = [set(role_map.get(key, ())) - shared for key in sorted(keys)]
	return sorted(set().union(*own)) if all(own) else []


def grade_role_plan(student_number: str, grade: int | None, *, is_obog: bool = False) -> RolePlan | None:
	"""学年のロールの付け外しを返す。OB/OG では、すべて外す。

	未設定のときと、学年が空欄・課程が分からないときは None（今のロールを変えない）。
	"""
	key = "" if is_obog else grade_role_key(student_number, grade)
	return None if key is None else _role_plan(GRADE_ROLE_IDS_ENV, key)
