"""役割: 学年が空欄の学生プロフィールに、学生番号から計算した学年を設定する（#350）

既定では件数を表示するだけで、何も書き込まない。学年が入っている行は変えない。
本人が後から空欄にした行も対象になるため、学年の列を追加した直後に 1 回だけ使う。

使い方（Backend のコンテナ内で実行する。DATABASE_URL が必要）:
	python -m app.scripts.set_student_grades           # 件数の確認だけ（dry-run）
	python -m app.scripts.set_student_grades --apply   # 反映する

出力するのは件数だけで、学生番号や Discord ID は出さない。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from app.core.grade import calculate_grade
from app.db.connection import _connect


def set_grades(apply: bool) -> dict[str, object]:
	"""学年が空欄の行の学年を計算し、apply が True なら保存する。件数だけを返す。"""
	with _connect() as conn:
		with conn.cursor() as cur:
			cur.execute("SELECT id, student_number FROM student_profiles WHERE grade IS NULL ORDER BY id")
			grades = [(profile_id, number, calculate_grade(number)) for profile_id, number in cur.fetchall()]
			targets = [row for row in grades if row[2] is not None]
			if apply:
				for profile_id, number, grade in targets:
					# 読み取りのあとに本人が学年か学生番号を変えた行は更新しない
					cur.execute(
						"UPDATE student_profiles SET grade = %s, updated_at = now() "
						"WHERE id = %s AND grade IS NULL AND student_number = %s",
						(grade, profile_id, number),
					)
		if apply:
			conn.commit()
	return {
		"mode": "apply" if apply else "dry-run",
		"to_set": len(targets),
		"by_grade": {str(grade): count for grade, count in sorted(Counter(grade for _, _, grade in targets).items())},
		"not_calculable": len(grades) - len(targets),
	}


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description="学年が空欄の学生プロフィールに、学生番号から計算した学年を設定する（#350）")
	parser.add_argument("--apply", action="store_true", help="変更を反映する（指定しなければ件数の確認だけ）")
	args = parser.parse_args(argv)
	print(json.dumps(set_grades(args.apply), ensure_ascii=False, indent=2))
	return 0


if __name__ == "__main__":
	sys.exit(main())
