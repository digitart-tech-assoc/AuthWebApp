#!/bin/bash

# 役割: デプロイ前に、未適用の DB マイグレーションがないかを確認する（deploy.sh / deploy--no-cache.sh から呼ぶ）
# 使用方法: ./check-migrations.sh <backend のイメージ>
#
# これからデプロイするイメージの中のマイグレーションと、.env の DATABASE_URL の DB を比べる（DB は変更しない）。
# すべて適用済みなら 0、未適用のものがある・確認できないときは 1 で終了する。
#
# 環境変数:
#   ALLOW_NEWER_DB=true  DB のほうがイメージより新しいときに、確認をせずに続ける（古いバージョンに切り戻すとき用）

set -u

IMAGE="${1:?使用方法: ./check-migrations.sh <backend のイメージ>}"

if [ ! -f .env ]; then
  echo "  ❌ Error: .env がないため、マイグレーションの状態を確認できません"
  exit 1
fi

# 接続文字列を引数に出さないよう、.env のまま渡す
run_alembic() {
  docker run --rm --env-file .env -e PGCONNECT_TIMEOUT=10 "$IMAGE" alembic "$@" 2>&1
}

# ログを除き、リビジョンの行だけを取り出す
revisions() {
  tr -d '\r' | grep -E '^[0-9A-Za-z_]+( \(head\))?$' || echo "（なし）"
}

if CHECK_OUTPUT="$(run_alembic current --check-heads)"; then
  echo "  ✓ 未適用のマイグレーションはありません"
  exit 0
fi

# --check-heads は、DB のリビジョンがイメージにない場合も「未適用」と同じ文言を返すため、current の結果と合わせて見分ける
CURRENT_OUTPUT="$(run_alembic current)"

case "$CURRENT_OUTPUT$CHECK_OUTPUT" in
  *"Can't locate revision identified by"*)
    if [ "${ALLOW_NEWER_DB:-}" = "true" ]; then
      echo "  ⚠ Warning: DB に、このイメージにないリビジョンが適用されています。ALLOW_NEWER_DB=true のため続けます"
      exit 0
    fi
    echo "  ❌ Error: DB に、このイメージにないリビジョンが適用されているため、デプロイを中止しました"
    echo "     コードが最新か確認してください。古いバージョンに切り戻すときは、そのバージョンが"
    echo "     今の DB で動くことを確かめたうえで、ALLOW_NEWER_DB=true を付けて実行してください"
    ;;
  *"Database is not on all head revisions"*)
    echo "  ❌ Error: 未適用のマイグレーションがあるため、デプロイを中止しました（本番の Backend は変わっていません）"
    echo "     DB の現在のリビジョン: $(echo "$CURRENT_OUTPUT" | revisions)"
    echo "     このイメージの最新    : $(run_alembic heads | revisions)"
    echo ""
    echo "  バックアップを取り、内容を確認してから次のコマンドで適用し、もう一度デプロイしてください:"
    echo "     docker run --rm --env-file .env $IMAGE alembic upgrade head"
    echo "  手順: docs/backend.md の「DB マイグレーション」"
    ;;
  *)
    # エラーの内容には接続先などが含まれうるため、そのまま表示しない
    echo "  ❌ Error: マイグレーションの状態を確認できないため、デプロイを中止しました（DB に接続できないなど）"
    echo "     原因は次のコマンドで確認できます（出力に接続先などが含まれることがあるため、共有するときは注意してください）:"
    echo "     docker run --rm --env-file .env $IMAGE alembic current --check-heads"
    ;;
esac
exit 1
