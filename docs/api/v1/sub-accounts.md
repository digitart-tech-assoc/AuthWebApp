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
* `eligible` は招待の対象になる種別か、`can_invite` は今招待を発行できるか（上限に達していないか）を表します。
