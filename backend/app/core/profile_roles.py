"""役割: 学生プロフィールの内容と Discord ロールの対応（#351・#352）

対応はロール名で持ち、ロール ID は DB の「学部学科」「学年」カテゴリから引く（app/db/profile_role_repository.py）。
push がロールを作り直して ID が変わっても、対応を直さずに済む。
対応に含まれ、かつカテゴリにあるロールだけを操作し、ほかのロールには触れない。
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Iterable, NamedTuple

logger = logging.getLogger(__name__)

# ロールを探すカテゴリの名前。予約カテゴリ（app.core.config.RESTRICTED_CATEGORY_NAMES）のため、一般メンバーはロールを作れない
DEPARTMENT_CATEGORY_NAME = "学部学科"
GRADE_CATEGORY_NAME = "学年"

# 画面の学部学科名（frontend/src/lib/validation.ts の ALL_DEPARTMENTS）-> 管理画面のロール名。
# キーは「学部 学科」または「学部」（大学院は「研究科 専攻」または「研究科」）。「学部 学科」の行を優先する。
# まだカテゴリにロールがない行があってもよい（該当する人のロールは変えず、警告ログを出す）。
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
	"理工学部 物理科学科": "理工-物理科学",
	"理工学部 数理サイエンス学科": "理工-数理サイエンス",
	"理工学部 化学・生命科学科": "理工-化学・生命科学",
	"理工学部 電気電子工学科": "理工-電気電子",
	"理工学部 機械創造工学科": "理工-機械創造工",
	"理工学部 経営システム工学科": "理工-経営システム",
	"理工学部 情報テクノロジー学科": "理工-情報テクノロジー",
	"社会情報学部": "社会情報学部",
	"地球社会共生学部": "地球社会共生学部",
	"コミュニティ人間科学部": "コミュニティ人間科学部",
	# 大学院。理工学研究科はコースごと、ほかは研究科ごとに分ける
	"理工学研究科 理工学専攻（基礎科学コース）": "理工院-基礎科学",
	"理工学研究科 理工学専攻（化学コース）": "理工院-化学",
	"理工学研究科 理工学専攻（機能物質創成コース）": "理工院-機能物質創成",
	"理工学研究科 理工学専攻（生命科学コース）": "理工院-生命科学",
	"理工学研究科 理工学専攻（電気電子工学コース）": "理工院-電気電子",
	"理工学研究科 理工学専攻（機械創造コース）": "理工院-機械創造",
	"理工学研究科 理工学専攻（知能情報コース）": "理工院-知能情報",
	"理工学研究科 理工学専攻（マネジメントテクノロジーコース）": "理工院-マネジメントテクノロジー",
	"文学研究科": "文学研究科",
	"教育人間科学研究科": "教育人間科学研究科",
	"経済学研究科": "経済学研究科",
	"法学研究科": "法学研究科",
	"経営学研究科": "経営学研究科",
	"国際政治経済学研究科": "国際政治経済学研究科",
	"総合文化政策学研究科": "総合文化政策学研究科",
	"社会情報学研究科": "社会情報学研究科",
	"国際マネジメント研究科": "国際マネジメント研究科",
	"法務研究科": "法務研究科",
	"会計プロフェッション研究科": "会計プロフェッション研究科",
}

# 課程と学年（grade_role_key）-> 管理画面のロール名。1 つの学年に複数のロールを付けられる
GRADE_ROLE_NAMES: dict[str, tuple[str, ...]] = {
	"B1": ("B1",),
	"B2": ("B2",),
	"B3": ("B3",),
	"B4": ("B4",),
	"M1": ("M1",),
	"M2": ("M2",),
	"D1": ("院生",),
	"D2": ("院生",),
	"D3": ("院生",),
}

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
	unmanageable: dict[str, str]
	"""ロール名 -> ロール ID（1 つに決まったが、Bot が操作できないため role_ids から除いたもの。#418）"""


def resolve_roles(
	category: str,
	names: Iterable[str],
	category_roles: Iterable[tuple[str, str]],
	unmanageable_role_ids: frozenset[str] = frozenset(),
) -> ResolvedRoles:
	"""対応にあるロール名を、カテゴリのロール (ロール ID, ロール名) から引く。1 つに決まらない名前は警告ログに出す。

	unmanageable_role_ids（Bot が操作できないロール）は、割当を変えても push で Discord に反映されないため、
	付け外しの対象から除いて警告ログに出す（#418）。
	"""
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
	found = {name: ids_by_name[name][0] for name in unique_names if len(ids_by_name.get(name, ())) == 1}
	unmanageable = {name: role_id for name, role_id in found.items() if role_id in unmanageable_role_ids}
	if unmanageable:
		logger.warning(
			"profile roles: roles the bot cannot manage in category %s are not changed: %s (check the bot role position)",
			category, ", ".join(sorted(unmanageable.values())),
		)
	role_ids = {name: role_id for name, role_id in found.items() if name not in unmanageable}
	return ResolvedRoles(role_ids, tuple(missing + duplicated), unmanageable)


def department_role_name(department: str) -> str | None:
	"""学部学科のロール名を返す。「学部 学科」の行がなければ「学部」（最初の空白より前）の行で引く。どちらもなければ None。"""
	words = department.split()
	return DEPARTMENT_ROLE_NAMES.get(" ".join(words)) or (DEPARTMENT_ROLE_NAMES.get(words[0]) if words else None)


def department_role_plan(department: str, roles: ResolvedRoles) -> RolePlan | None:
	"""学部学科のロールの付け外しを返す。対応にない学部学科（手入力など）では、どのロールも付けない。

	付けるロールが 1 つに決まらないときと、Bot が操作できないときは None（今のロールを変えない）。
	管理画面でロール名を変えたときなどに、今のロールまで外さないため。
	"""
	name = department_role_name(department)
	if not roles.role_ids or (name is not None and name not in roles.role_ids):
		return None
	desired = frozenset() if name is None else frozenset({roles.role_ids[name]})
	return RolePlan(frozenset(roles.role_ids.values()), desired)


def grade_role_key(student_number: str, grade: int | None) -> str | None:
	"""学年のロールの対応のキー（学部 3 年なら "B3"、修士 1 年なら "M1"）。学年が空欄か、課程が分からなければ None。

	課程が分かるのは 8 桁の学生番号だけ（core/grade.py と同じ）。
	"""
	number = student_number.strip()
	prefix = _COURSE_PREFIXES.get(number[:1]) if len(number) == 8 else None
	return None if grade is None or prefix is None else f"{prefix}{grade}"


def grade_only_role_ids(keys: frozenset[str], roles: ResolvedRoles) -> list[str]:
	"""keys の学年だけに付くロールを返す。ほかの学年にも付くロール（院生など）と、まだ Discord にないロールは除く。

	付くロールがない学年が 1 つでもあれば、空のリストを返す（その学年にだけ知らせ損ねないため）。
	"""
	shared = {name for key, names in GRADE_ROLE_NAMES.items() if key not in keys for name in names}
	own = [
		{
			roles.role_ids[name] for name in GRADE_ROLE_NAMES.get(key, ())
			if name not in shared and not roles.role_ids.get(name, "draft-").startswith("draft-")
		}
		for key in sorted(keys)
	]
	return sorted(set().union(*own)) if all(own) else []


def grade_role_plan(
	student_number: str, grade: int | None, roles: ResolvedRoles, *, is_obog: bool = False,
) -> RolePlan | None:
	"""学年のロールの付け外しを返す。OB/OG では、学年が空欄でもすべて外す。

	学年が空欄・課程が分からないときと、付けるロールが 1 つでも決まらないか Bot が操作できないときは None（今のロールを変えない）。
	"""
	key = grade_role_key(student_number, grade)
	names = () if is_obog else GRADE_ROLE_NAMES.get(key) if key is not None else None
	if not roles.role_ids or names is None or any(name not in roles.role_ids for name in names):
		return None
	return RolePlan(frozenset(roles.role_ids.values()), frozenset(roles.role_ids[name] for name in names))
