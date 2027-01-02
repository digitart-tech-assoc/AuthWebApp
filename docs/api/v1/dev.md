# 開発用ロール切替 API 仕様 (`/api/v1/dev`)

本ドキュメントは、ローカル開発およびステージング環境において、フロントエンドの `DevRoleSwitcher` コンポーネント等から呼び出されるロール切替ツールの API 仕様です。

> [!WARNING]
> **本番環境での自動遮断**:
> 本 API は `FASTAPI_ENV` が開発用値（`development`, `dev`, `local`）に設定されている場合のみ有効化されます。本番環境（`production`）では多層防御により `404 Not Found` が返却され、API ルート自体が無効化されます。

---

## GET `/api/v1/dev/state`

現在ログインしている開発ユーザーの見かけの権限と本来の権限、および利用可能なロール一覧を取得します。

* **認可レベル**: `Authenticated`（開発環境のみ）
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`

### レスポンス (200 OK)
```json
{
  "discord_id": "123456789012345678",
  "current_role": "admin",
  "is_paid": false,
  "real_role": "member",
  "real_is_paid": true,
  "overridden": true,
  "available_roles": ["admin", "member", "none", "obog", "pre_member", "sub_user"]
}
```

- `current_role` / `is_paid`: 見かけの権限と支払い状態。切り替えていなければ、本来の値と同じ。
- `real_role` / `real_is_paid`: DB にある本来の値。
- `overridden`: 見かけの権限に切り替えているか。

---

## POST `/api/v1/dev/switch-role`

現在ログインしている開発ユーザーの見かけの権限を切り替えます。**DB には書き込みません**（#471）。

* **認可レベル**: `Authenticated`（開発環境のみ）
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**:
```json
{
  "role": "admin",
  "is_paid": false
}
```

`is_paid` は、`pre_member` の未払い・支払い済みを選ぶためのものです。

### レスポンス (200 OK)
```json
{
  "success": true,
  "discord_id": "123456789012345678",
  "new_role": "admin",
  "is_paid": false,
  "message": "見かけの権限を admin に切り替えました"
}
```

Discord ID が紐づいていないとき、`role` が無効なときは `400` を返します。

### 切り替えの動き
- 選んだ権限は Backend のメモリに、ログインしているユーザーごとに置きます。どの順に切り替えても、会員種別・支払い・履歴は変わりません。ほかのユーザーにも影響しません。
- 本来の権限と同じものを選ぶ（画面では「本来の権限に戻す」を押す）か、Backend を再起動すると、本来の権限に戻ります。ログアウトしても戻りません。
- `FASTAPI_ENV` が開発用値でなければ、見かけの権限は使われません。

| 処理 | 使う権限 |
|---|---|
| `/auth/me` の `app_role`、`require_member` / `require_admin` による API の制限、画面の出し分け、入会資格の表示（`/student/validate-eligibility`） | 見かけ |
| 認証コードの送信と本入会の資格、サブアカウントの登録、会員一覧など、DB の会員種別や支払いを直接調べる処理。Bot と Discord のロール | 本来 |

> [!CAUTION]
> 変わらないのは、切り替えの操作そのものによる DB の値だけです。**見かけの admin で保存や同期をすると、接続している DB と Discord に実際に反映されます。** 本番の DB につないでいるときは、特に注意してください。

---

## コマンド版（`dev_switch_role.py`）
DB の会員種別と支払いを直接書き換えます。元の状態は保存しないため、**開発用の DB の、試験用のアカウントにだけ使ってください**。

| 選んだロール | 会員種別 | 支払い |
|---|---|---|
| `admin` | `admin` を付ける。ほかの種別は残す | 変えない |
| すでに持っている種別 | ほかの種別（`admin` など）を外す | 変えない（`pre_member` だけは、選んだ支払い状態に合わせる） |
| それ以外 | 今の種別をすべて消し、選んだ種別を付ける | 取り消す。`pre_member+paid` なら記録し直す |

- member → admin → member は元に戻りますが、**3 行目の切り替え（member → none → member など）は元に戻りません。** 支払いは取り消され、会員種別を付けた日時が変わります。
- Discord で admin ロールを持っていない人の `admin` は、Bot の定期的な照合と「Discord から同期」で外れ、残っている種別に戻ります。
