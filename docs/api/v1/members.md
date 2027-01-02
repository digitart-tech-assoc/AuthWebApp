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

* `discord_username`: Discord のユーザー名（`username`）。ニックネームや表示名には置き換えない
* `discord_display_name`: サーバーでのニックネーム。なければ Discord の表示名（`global_name`）、それもなければユーザー名
* Discord の名前は、最後の「Discord から同期」（[roles.md](roles.md) の `POST /api/v1/roles/members/sync`）で `discord_accounts` に保存した値を返す（#453）。Discord で変えた名前は、次の同期まで反映されない。サーバーを抜けた人は、抜ける前に保存した名前になる
  * 名前が保存されていない人（同期の後に参加した人など）がいるときだけ、Discord から全メンバーの一覧をまとめて取得して補う（1000 人ごとに 1 リクエスト）。抜けたと分かっている人だけなら取得しない
  * それでも分からない人は、`discord_username` が `(ユーザー情報取得失敗)`、`discord_display_name` が `null` になる。Discord からの取得に失敗しても、一覧は返す
* `name`・`student_number`・`form_type`: その人に結び付いた申請の内容。「Discord で参加」（[join.md](join.md#post-apiv1joindiscord)）で結び付くほか、招待リンクから参加した人も、本入会で大学メールを確認すると、同じメールの認証済みの申請が結び付く（#366）。結び付きがない人は `null`。複数の申請に結び付いている人は、最後に結び付けた申請を使う
* 本入会を終えた人（`join_status` が `completed`）の `name`・`student_number` は、登録済みのプロフィール（`student_profiles`）の値を優先し、なければ申請の値を使う（#422）
* `student_number`: 在学生向けフォーム（`aoyama-student`）の大学メールから求める。ほかの区分は、プロフィールの値がなければ `null`
* `join_status`: `not_applied`（仮入会のまま）または `completed`（本入会を終えた）。申請だけして完了していない状態は、本入会の処理にないため設けていない
* `assigned_at` は仮入会日、`joined_at` は本入会日。本入会で `pre_member` の行を消すため、本入会を終えた人の `assigned_at` は `null` になる

氏名・学生番号は個人情報のため、ログ・エラーには出しません。

---

## POST `/api/v1/members/paid_invitation/register`

管理者が入会費の支払いを確認した際、対象の Discord ID の人（`people`）の支払いとして `payments` に記録します（#365。サブアカウントなら、持ち主の支払いになります）。記録したことは、同じトランザクションで監査ログに残します（[db.md](../../db.md) の `role_audit_logs`。#349）。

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
* `409 Conflict`（`detail.code = "already_recorded"`）: 取り消していない記録がすでにある。取り消せる人が入れ替わらないよう、上書きしない

---

## POST `/api/v1/members/paid_invitation/cancel`

入会費の支払い記録を取り消します（#349）。記録の行は消さず、取り消した人・日時・理由を `payments` に残します（#365）。監査ログにも残します。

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
* `payments` から取得する（#365）。履歴を残し始める前（#349 より前）の記録も含む

---

## POST `/api/v1/members/member/add`

管理者がユーザーを正式メンバー（本会員）として承認し、本会員ロールを付与します。

同じトランザクションで、`user_memberships` の `pre_member` の行を消して `member` の行を作り、ロールの割当（`role_member_assignments`）も合わせます（#251）。`MEMBER_ROLE_IDS` のロールの割当を追加し、`PRE_MEMBER_ROLE_ID` のロールの割当を外します。実際に変えた割当は監査ログ（`operation = 'member_add'`、`target_type = 'member_roles'`）に記録します。Discord のロールは、次の push で反映します。すでに `member` の行がある場合は何も変更しません。sub_user / obog の行または sub垢 ロールの割当がある人は、2 つの種別を持つことになるため `400 Bad Request`（`"Failed to add member"`）を返し、何も変更しません。この確認より前に、会員種別を変える全経路で共通のアドバイザリーロックを取り、管理画面の保存などと直列化します（[db.md](../../db.md) の `user_memberships`。#264）。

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

期限が切れた仮会員を外します。Bot が 1 日 1 回と、起動したときに呼びます。

* **認可レベル**: `Internal`（`SHARED_SECRET`）
* **期限**: `memberships.expires_at`（[db.md](../../db.md) の `memberships`）。登録した経路と、支払いの有無は問いません。

  | 対象 | 期限（日本時間のその日の終わり） |
  |---|---|
  | 在学生の申請と結び付いた人 | 卒業予定年の 3 月 31 日（学部 4 年・修士 2 年・博士 3 年で計算） |
  | 入学見込みの申請と結び付いた人 | 申請した年の 4 月 30 日 |
  | 上の方法で計算できない人（申請と結び付いていない人、標準の年数を超えて在学している人など） | 登録した年度の翌年度の 4 月 30 日 |

* **行うこと**: 共通のアドバイザリーロックを取り、1 つのトランザクションで次を行います（#426）。
  * `user_memberships` の `pre_member` の行と、`PRE_MEMBER_ROLE_ID` のロールの割当を外す。Discord のロールは、次の push で外れます
  * `memberships` の行を終え（`end_reason` は `expired`）、`people.withdrawn_at` を入れる。14 日後から、登録情報の削除（[backend.md](../../backend.md) の `purge_withdrawn`）の対象になります
  * `role_audit_logs`（`operation = 'pre_member_expire'`）と `pre_member_removal_log` に記録する
* 支払いの記録は消しません。

### レスポンス (200 OK)
`removed` は外した人数です。
```json
{
  "ok": true,
  "data": { "removed": 3 }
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

`member` / `sub_user` / `obog` の行、または sub垢 ロール（`SUB_USER_ROLE_IDS`）の割当がある人は、pre-member と同時に持てない種別のため登録しません（サーバーを抜けて再参加した会員や OB/OG など）。何も変更せず、`200 OK` で `created: false` を返します。別のアカウントに統合した前のアカウント（`discord_accounts.account_type` が `former`。#429）も登録せず、`membership_type: "former"` を返します。Bot は応答の `membership_type` を見て、参加時に付けるロールを決めます（[discord-bot.md](../../discord-bot.md)。#342）。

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

`membership_type` は処理後の会員種別です。`pre_member` のほか、登録しなかった人では `member` / `sub_user` / `obog` のどれかになります。行がなく sub垢 ロールの割当だけがある人は `sub_user` です。2 つ以上の行がある人（既存データ）は、`sub_user`、`member`、`obog` の順に優先します。

登録しなかった場合の `result` は `created` が `false` になり、`message` に理由が入ります。

| `message` | 理由 |
|---|---|
| `"Already in pre_member"` | すでに `pre_member` の行がある（割当がなければ追加し、`role_assignment_created` が `true` になる） |
| `"Already member, sub_user or obog"` | `member` / `sub_user` / `obog` の行、または sub垢 ロールの割当がある（`assigned_at` / `assigned_by` は `null`） |

### エラーレスポンス
* `400 Bad Request`: 登録に失敗した場合（`"Failed to register pre-member"`。やり直してもデッドロックした場合を含む）。何も変更しません。

---

## POST `/api/v1/members/internal/admin/sync`

Discord Bot が admin ロールの変更、またはサーバーからの退出を検知した際に呼び出す内部エンドポイント（[discord-bot.md](../../discord-bot.md)。#252）。1 人分の `user_memberships` の `admin` の行を、Discord の状態に合わせます。

* **認可レベル**: `Internal`（`SHARED_SECRET`）
* **リクエストボディ**:
```json
{
  "discord_id": "123456789012345678",
  "left_guild": false
}
```

* `left_guild`（省略可。既定は `false`）は、サーバーからの退出の通知であることを表します。`true` で `admin` の行がない場合は、消すものがないため、Discord API を呼ばずに `is_admin: false`、`changed: false` を返します（一度に多くの人が抜けたときに、直列化の待ちが長くならないようにするため）。行がある場合は、`false` のときと同じく Discord の状態で判定します。
* admin かどうかは、Backend が Discord API で取り直したロールと `ADMIN_ROLE_IDS` で判定します。通知の順序が入れ替わっても、最後は Discord の状態に一致します。
* `ADMIN_ROLE_IDS` のいずれかのロールを持っていれば行を追加し、持っていない場合やサーバーにいない場合は削除します。サーバーにいない人の行は、`ADMIN_ROLE_IDS` の設定が正しくなくても削除します（どのロールが設定されていても admin ではないため）。既存の行の `assigned_by` / `assigned_at` は変更しません。
* 変更するのは `admin` の行だけです。ほかの会員種別の行と、ロールの割当（`role_member_assignments`）は変更しません。admin ロールの割当の表示は、次の `POST /api/v1/roles/members/sync` で更新されます。
* 行を追加または削除したときだけ、同じトランザクションで監査ログ（`operation = 'admin_role_change'`、`target_type = 'membership'`）に記録します。
* `POST /api/v1/roles/members/sync`、`POST /api/v1/members/internal/admin/reconcile` と、このエンドポイント同士は、Discord の取得から DB の更新までを直列化します（Backend のプロセス内のロック）。先に取得した古い状態で、後から上書きしないためです。

### レスポンス (200 OK)
```json
{
  "ok": true,
  "discord_id": "123456789012345678",
  "is_admin": false,
  "changed": true
}
```

`is_admin` は Discord で admin ロールを持っているか、`changed` は行を追加または削除したかを表します。

### エラーレスポンス
どの場合も行は変更しません。
* `400 Bad Request`: `ADMIN_ROLE_IDS` が未設定、または設定したロールが Discord にない場合（サーバーにいる人だけ。`"Admin role IDs are not configured correctly"`）
* `401 Unauthorized`: `SHARED_SECRET` がない、または誤っている場合
* `422 Unprocessable Entity`: `discord_id` が数字でない場合
* `502 Bad Gateway`: Discord API の取得、または DB の更新に失敗した場合（`"Failed to sync admin membership"`）

---

## POST `/api/v1/members/internal/admin/reconcile`

全員分の `user_memberships` の `admin` の行を、Discord の状態に合わせる内部エンドポイントです（#404）。Bot の停止中の変更など、`internal/admin/sync` の通知では反映できなかったものを補うため、Discord Bot が起動時・再接続時と 1 時間ごとに呼び出します（[discord-bot.md](../../discord-bot.md)）。

* **認可レベル**: `Internal`（`SHARED_SECRET`）
* **リクエストボディ**: なし
* Discord API でサーバーの全メンバーを取得し、`ADMIN_ROLE_IDS` のいずれかのロールを持つ人の行を追加し、持たない人とサーバーにいない人の行を削除します。既存の行の `assigned_by` / `assigned_at` は変更しません。
* `ADMIN_ROLE_IDS` が未設定、または設定したロールが Discord にない場合は、サーバーにいる人の行を変更せず、サーバーにいない人の行だけを削除します。`admin_roles_valid` が `false` になります。
* 変更するのは `admin` の行だけです。追加または削除した行ごとに、同じトランザクションで監査ログ（`operation = 'admin_reconcile'`、`target_type = 'membership'`）に記録します。
* `internal/admin/sync`、`POST /api/v1/roles/members/sync` と直列化します。

### レスポンス (200 OK)
```json
{
  "ok": true,
  "admin_roles_valid": true,
  "added": 0,
  "removed": 1
}
```

`added` / `removed` は、追加・削除した `admin` の行の数です。

### エラーレスポンス
どの場合も行は変更しません。
* `401 Unauthorized`: `SHARED_SECRET` がない、または誤っている場合
* `502 Bad Gateway`: Discord API の取得（メンバーが 0 件の場合を含む）、または DB の更新に失敗した場合（`"Failed to reconcile admin memberships"`）

---

## POST `/api/v1/members/internal/role-audit-logs`

Discord Bot が Discord で付け外ししたロールを、監査ログ（`role_audit_logs`）に記録する内部エンドポイント（#229）。

* **認可レベル**: `Internal`（`SHARED_SECRET`）
* **リクエストボディ**:
```json
{
  "operation": "bot_reconcile",
  "request_id": "00000000-0000-4000-8000-000000000001",
  "changes": [{ "discord_id": "123456789012345678", "added": ["1111"], "removed": [] }]
}
```

* `operation` は `bot_member_join`（サーバー参加時の付与）か `bot_reconcile` です。
* `request_id` は、push から起動された reconcile では push と同じ値、それ以外では Bot が作った UUID を送ります。省略すると新しい値で記録します。
* 同じ `request_id`・`operation` の記録がすでにあれば、何も書かずに `recorded: 0` を返します。Bot は通信エラーと 5xx のときに同じ内容を送り直すため、記録した後に応答だけが失われても二重になりません。
* 1 人につき 1 行を `system = 'discord'`、`target_type = 'member_roles'` で記録します。付け外しのない人は記録しません。

### レスポンス (200 OK)
```json
{ "ok": true, "recorded": 1 }
```
