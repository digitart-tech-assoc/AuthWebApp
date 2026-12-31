# サブアカウント API 仕様 (`/api/v1/sub-accounts`)

本アカウント（member・OB/OG）が招待リンクを発行し、サブアカウントを登録するための API の仕様です（#339）。

条件を満たさないときの `detail` は `{"code": "<種類>", "message": "<説明>"}` の形です。画面は `code` で文言を出し分けます。

---

## POST `/api/v1/sub-accounts/invites`

サブアカウントの招待を発行します。

* **認可レベル**: `Member`。発行できるのは `user_memberships` に `member` か `obog` の行があり、`sub_user` の行がない人だけです。
* **レート制限**: discord_id ごとに 10 回 / 10 分（`SUB_ACCOUNT_INVITE_RATE_LIMIT`）
* **リクエストボディ**: なし

### レスポンス (200 OK)
```json
{
  "token": "<招待トークン>",
  "expires_at": "2026-12-25T12:30:00+00:00"
}
```

* 招待は 1 回限りで、有効期限は 30 分です（`SUB_ACCOUNT_INVITE_EXPIRY_MINUTES`）。
* トークンを返すのはこのときだけです。DB にはハッシュ（SHA-256）だけを保存し、ログと監査ログには出しません。
* 新しく発行すると、同じ人が前に発行した未使用の招待は使えなくなります。

### エラー
| ステータス | `code` | 意味 |
|---|---|---|
| 403 | `issuer_not_eligible` | member でも OB/OG でもない、またはサブアカウント |
| 409 | `limit_reached` | 紐づくサブアカウントの数が上限（`SUB_ACCOUNT_LIMIT`。現在は 1）に達している |
| 503 | `not_configured` | Backend に `SUB_USER_ROLE_IDS` が設定されていない。何も変更せず、Backend のログに警告を出す（#419） |

---

## POST `/api/v1/sub-accounts/invites/preview`

招待の確認画面に出す情報を返します。何も変更しません。

* **認可レベル**: `Authenticated`（Discord 連携済み）。サブアカウントにする Discord アカウントでログインして呼びます。
* **レート制限**: `accept` と合わせて、discord_id ごとに 20 回 / 10 分（`SUB_ACCOUNT_INVITE_USE_RATE_LIMIT`）
* **リクエストボディ**: `{"token": "<招待トークン>"}`（アクセスログに残らないよう、URL には入れません）

### レスポンス (200 OK)
```json
{
  "issuer": {"username": "sample", "display_name": "見本"},
  "expires_at": "2026-12-25T12:30:00+00:00",
  "registered": false
}
```

* `issuer` は招待した人です。名前を取得できなければ `null` になります。Discord ID は返しません。
* `registered` は、ログイン中のアカウントがこの招待で登録済みなら `true` です。

エラーは `accept` と同じです。

---

## POST `/api/v1/sub-accounts/invites/accept`

ログイン中のアカウントを、招待した人のサブアカウントとして登録します。

* **認可レベル・レート制限・リクエストボディ**: `preview` と同じ

次の変更を 1 つのトランザクションで行い、監査ログ（`operation = 'sub_account_register'`）に記録します。

1. `sub_user` の行（`owner_discord_id` は招待した人）と、sub垢 ロールの割当を追加する
2. `pre_member` の行と、pre-member ロールの割当を外す
3. 招待を使用済みにする

保存した後、サーバーに参加済みなら Discord のロールを更新し、未参加なら Discord の招待 URL を作ります。Discord の処理に失敗しても、登録は取り消しません。同じ人がもう一度呼ぶと、登録は変えずに Discord の処理だけをやり直します。

### レスポンス (200 OK)
```json
{
  "registered": true,
  "in_server": false,
  "roles_synced": false,
  "discord_invite_url": "https://discord.gg/xxxx"
}
```

* `in_server`: サーバーに参加しているか。確認できなければ `null`
* `roles_synced`: 参加済みの人のロールを更新できたか
* `discord_invite_url`: 未参加の人への招待（1 回限り・1 週間有効）。作れなければ `null`

### エラー
| ステータス | `code` | 意味 |
|---|---|---|
| 404 | `invite_not_found` | 招待がない（発行し直して無効になったものを含む） |
| 409 | `invite_used` | 使用済み |
| 410 | `invite_expired` | 期限切れ |
| 409 | `self_invite` | 招待を発行した本人が開いた |
| 409 | `already_member` | member・OB/OG・admin のアカウント |
| 409 | `already_sub_account` | すでにサブアカウント |
| 409 | `has_member_records` | 支払いの記録か学生情報がある（#364） |
| 403 | `issuer_not_eligible` | 招待した人が member でも OB/OG でもなくなった |
| 409 | `limit_reached` | 招待した人のサブアカウントの数が上限に達している |
| 503 | `not_configured` | Backend に `SUB_USER_ROLE_IDS` が設定されていない。何も変更せず、Backend のログに警告を出す（#419） |

---

## GET `/api/v1/sub-accounts`

自分に紐づくサブアカウントの一覧を返します。

* **認可レベル**: `Member`

### レスポンス (200 OK)
```json
{
  "sub_accounts": [
    {
      "discord_id": "123456789012345678",
      "registered_at": "2026-12-25T12:10:00+00:00",
      "username": "sample",
      "display_name": "見本",
      "avatar": null
    }
  ],
  "limit": 1,
  "eligible": true,
  "can_invite": false
}
```

* `username`・`display_name`・`avatar` は `guild_members` の値です。登録した直後などで情報がなければ、Discord から取得します。取得できなければ `null` です。
* `eligible` は招待の対象になる種別か、`can_invite` は今招待を発行できるか（上限に達していないか）を表します。`SUB_USER_ROLE_IDS` が未設定かどうかは反映しません（発行したときに `not_configured` を返します）。
