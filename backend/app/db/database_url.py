"""DATABASE_URL の変換ユーティリティ。"""

from __future__ import annotations

import re

_DRIVERLESS_POSTGRES_SCHEME = re.compile(r"^postgres(?:ql)?://")


def with_psycopg_driver(url: str) -> str:
	"""ドライバ未指定の PostgreSQL URL に psycopg (v3) を明示する。

	SQLAlchemy の既定のドライバはバージョンによって違う（2.0 は psycopg2、2.1 以降は psycopg）ため、
	どちらでも psycopg を使うよう `postgresql+psycopg://` に書き換える。
	ドライバが明示済みの URL や PostgreSQL 以外の URL はそのまま返す。
	"""
	return _DRIVERLESS_POSTGRES_SCHEME.sub("postgresql+psycopg://", url, count=1)
