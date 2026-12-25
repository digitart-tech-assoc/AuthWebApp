# 会員管理・入会費清算 API 仕様 (`/api/v1/members`)

本ドキュメントは、管理者による仮入会者の把握、部費（入会費）支払いの照合・登録、正式メンバー昇格、期限切れロールの自動解除に関する API 仕様です。

---

## GET `/api/v1/members/pre_member/list`

仮入会者（`user_memberships` の `pre_member`）の一覧と、入会費の支払い状態、結び付いた申請の内容を取得します。

* **認可レベル**: `Admin`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **クエリパラメータ**（どちらも任意）:
  * `search`: Discord ID の部分一致
  * `include_joined`: `true` で、今年度に本入会を終えた人（`member`）も含める（#325）。年度は 4 月 1 日 0 時（日本時間）に切り替わり、`member` の行の `assigned_at` で判定する

### レスポンス (200 OK)
```json
{
  "ok": true,
  "data": [
    {
      "discord_id": "123456789012345678",
      "discord_username": "sample_user",
      "discord_display_name": "見本",
      "assigned_at": "2026-04-10T10:00:00+00:00",
      "joined_at": null,
      "join_status": "not_applied",
      "is_paid": true,
      "name": "見本 太郎",
      "student_number": "1A125001",
      "form_type": "aoyama-student"
    }
  ]
}
```

* `name`・`student_number`・`form_type`: 「Discord で参加」で結び付いた申請（[join.md](join.md#post-apiv1joindiscord)）の内容。結び付きがない人は `null`。複数の申請に結び付いている人は、最後に結び付けた申請を使う
* `student_number`: 在学生向けフォーム（`aoyama-student`）の大学メールから求める。ほかの区分は `null`
* `join_status`: `not_applied`（仮入会のまま）または `completed`（本入会を終えた）。申請だけして完了していない状態は、本入会の処理にないため設けていない
* `assigned_at` は仮入会日、`joined_at` は本入会日。本入会で `pre_member` の行を消すため、本入会を終えた人の `assigned_at` は `null` になる

氏名・学生番号は個人情報のため、ログ・エラーには出しません。

---

## POST `/api/v1/members/paid_invitation/register`

管理者が入会費の支払いを確認した際、対象の Discord ID に対して支払いを記録します。記録したことは、同じトランザクションで監査ログに残します（[db.md](../../db.md) の `role_audit_logs`。#349）。

* **認可レベル**: `Admin`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**（`note` は任意。個人情報は書かない）:
```json
{
  "discord_id": "123456789012345678",
  "note": "新歓ブースにて現金受取"
}
```

### レスポンス (200 OK)
```json
{
  "ok": true,
  "data": {
    "discord_id": "123456789012345678",
    "created": true,
    "assigned_at": "2026-04-10T10:00:00+00:00",
    "assigned_by": "987654321098765432"
  }
}
```

### エラー
* `409 Conflict`（`detail.code = "already_recorded"`）: すでに記録がある。取り消せる人が入れ替わらないよう、上書きしない

---

## POST `/api/v1/members/paid_invitation/cancel`

入会費の支払い記録を取り消します（#349）。記録の行を削除し、取り消した記録と理由を監査ログに残します。

* **認可レベル**: `Admin`（その支払いを記録した本人だけ）
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**（`reason` は必須。前後の空白を除いて 1〜500 文字。個人情報は書かない）:
```json
{
  "discord_id": "123456789012345678",
  "reason": "別の人に記録したため"
}
```

### レスポンス (200 OK)
```json
{ "ok": true }
```

### エラー
`detail` は `{"code": "...", "message": "..."}` です。

| ステータス | `code` | 意味 |
|---|---|---|
| `404` | `not_recorded` | 支払いの記録がない |
| `403` | `not_recorder` | 記録した本人ではない |
| `409` | `already_joined` | 本入会が済んでいる（会員種別が `member` または `obog`） |

---

## GET `/api/v1/members/paid_invitation/{discord_id}/history`

入会費の支払いの記録と取り消しの履歴を、新しい順に取得します（#349）。

* **認可レベル**: `Admin`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`

### レスポンス (200 OK)
```json
{
  "ok": true,
  "data": {
    "can_cancel": false,
    "history": [
      {
        "occurred_at": "2026-04-10T10:05:00+00:00",
        "action": "canceled",
        "note": "新歓ブースにて現金受取",
        "reason": "別の人に記録したため",
        "actor_name": "admin_sample"
      },
      {
        "occurred_at": "2026-04-10T10:00:00+00:00",
        "action": "recorded",
        "note": "新歓ブースにて現金受取",
        "reason": null,
        "actor_name": "admin_sample"
      }
    ]
  }
}
```

* `can_cancel`: 呼び出した admin が、今の記録を取り消せるか
* `actor_name`: 操作した管理者の名前（`guild_members` の表示名、なければユーザー名）。取得できない場合は `null`
* #349 より前の記録は含まない

---

## POST `/api/v1/members/member/add`

管理者がユーザーを正式メンバー（本会員）として承認し、本会員ロールを付与します。

同じトランザクションで、`user_memberships` の `pre_member` の行を消して `member` の行を作り、ロールの割当（`role_member_assignments`）も合わせます（#251）。`MEMBER_ROLE_IDS` のロールの割当を追加し、`PRE_MEMBER_ROLE_ID` のロールの割当を外します。実際に変えた割当は監査ログ（`operation = 'member_add'`、`target_type = 'member_roles'`）に記録します。Discord のロールは、次の push で反映します。すでに `member` の行がある場合は何も変更しません。sub_user の行または sub垢 ロールの割当がある人は、member と sub垢 の両方を持つことになるため `400 Bad Request`（`"Failed to add member"`）を返し、何も変更しません。この確認より前に、会員種別を変える全経路で共通のアドバイザリーロックを取り、管理画面の保存などと直列化します（[db.md](../../db.md) の `user_memberships`。#264）。

* **認可レベル**: `Admin`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**:
```json
{
  "discord_id": "123456789012345678",
  "note": "本入会手続き完了承認"
}
```

### レスポンス (200 OK)
```json
{
  "ok": true,
  "discord_id": "123456789012345678",
  "result": "member_added"
}
```

---

## POST `/api/v1/members/pre_member/cleanup`

仮入会期間（有効期限）が経過したユーザーの仮入会ロールを自動解除し、監査ログ（`pre_member_removal_log`）に記録します。定期実行バッチまたは管理者手動トリガーで実行されます。

* **認可レベル**: `Admin` または `Internal`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>` または `Authorization: Bearer <SHARED_SECRET>`

### レスポンス (200 OK)
```json
{
  "ok": true,
  "removed_count": 3,
  "removed_users": ["123456789012345678", "234567890123456789"]
}
```

---

## POST `/api/v1/members/pre_member/register`

Discord Bot が新規参加者を検知した際に呼び出す内部登録エンドポイント。

* **認可レベル**: `Internal`（`SHARED_SECRET`）
* **リクエストボディ**:
```json
{
  "discord_id": "123456789012345678",
  "source": "P"
}
```

同じトランザクションで、`user_memberships` に `pre_member` の行を作り、`PRE_MEMBER_ROLE_ID` のロールの割当（`role_member_assignments`）を追加します。確認より前に、会員種別を変える全経路で共通のアドバイザリーロックを取り、管理画面の保存などと直列化します。デッドロックで失敗した場合は 1 回だけやり直します（[db.md](../../db.md) の `user_memberships`。#276）。

`member` / `sub_user` の行、または sub垢 ロール（`SUB_USER_ROLE_IDS`）の割当がある人は、pre-member と同時に持てない種別のため登録しません（サーバーを抜けて再参加した会員など）。何も変更せず、`200 OK` で `created: false` を返します。`obog` の行だけの人は登録します。Bot は応答の `membership_type` を見て、参加時に付けるロールを決めます（[discord-bot.md](../../discord-bot.md)。#342）。

### レスポンス (200 OK)
```json
{
  "ok": true,
  "discord_id": "123456789012345678",
  "result": {
    "discord_id": "123456789012345678",
    "created": true,
    "membership_type": "pre_member",
    "message": null,
    "assigned_at": "2026-04-01T12:00:00+00:00",
    "assigned_by": "P",
    "pre_member_role_id": "234567890123456789",
    "role_assignment_created": true
  }
}
```

`membership_type` は処理後の会員種別です。`pre_member` のほか、登録しなかった人では `member`（`member` の行があり、`sub_user` の行がない）または `sub_user`（`sub_user` の行がある、または `member` の行がなく sub垢 ロールの割当がある）になります。両方の行がある人（既存データ）は、Bot のロール同期と同じく `sub_user` を優先します。

登録しなかった場合の `result` は `created` が `false` になり、`message` に理由が入ります。

| `message` | 理由 |
|---|---|
| `"Already in pre_member"` | すでに `pre_member` の行がある（割当がなければ追加し、`role_assignment_created` が `true` になる） |
| `"Already member or sub_user"` | `member` / `sub_user` の行、または sub垢 ロールの割当がある（`assigned_at` / `assigned_by` は `null`） |

### エラーレスポンス
* `400 Bad Request`: 登録に失敗した場合（`"Failed to register pre-member"`。やり直してもデッドロックした場合を含む）。何も変更しません。
