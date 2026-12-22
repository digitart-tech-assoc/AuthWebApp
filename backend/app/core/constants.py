"""役割: 共通定数定義

環境判定やシステム横断で利用される定数を管理する。
"""

from __future__ import annotations

# 開発環境とみなす FASTAPI_ENV の値（ホワイトリスト）
DEV_ENVS: frozenset[str] = frozenset({"development", "dev", "local"})
_DEV_ENVS: frozenset[str] = DEV_ENVS

# 新規ロールの作成を Discord に知らせるメッセージの文面。{roles} は作成したロールのメンションに置き換える。
# URL を <> で囲むのは、リンクのプレビュー（埋め込み）を表示させないため
ROLE_CREATED_MESSAGE: str = (
	"新しいロール {roles} が作成されました。\n"
	"自分に付けておくと、関連するお知らせに気づきやすくなります！ → <https://auth.digitart.jp/roles>"
)
