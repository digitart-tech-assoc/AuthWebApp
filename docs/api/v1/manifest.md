# マニフェスト API 仕様 (`/api/v1/manifest`)

本ドキュメントは、宣言型ロールマニフェスト（カテゴリ・ロール・メンバー割当）の取得、一括保存、差分保存に関する API 仕様です。

---

## データモデル定義

### Category（カテゴリ）
| フィールド | 型 | デフォルト | 説明 |
| :--- | :--- | :--- | :--- |
| `id` | string | - | カテゴリID（UUID等） |
| `name` | string | - | カテゴリ名（例: "学年", "役職"） |
| `display_order` | integer | `0` | 画面上の並び順 |
| `is_collapsed` | boolean | `false` | 初期状態で折りたたむか |
| `permissions` | integer | `0` | カテゴリ単位の権限ビットフラグ |
| `is_restricted` | boolean | `false` | 管理者のみ編集可能な保護カテゴリか |

### Role（ロール）
| フィールド | 型 | デフォルト | 説明 |
| :--- | :--- | :--- | :--- |
| `role_id` | string | - | Discord ロールID（Snowflake） |
| `name` | string | - | ロール名 |
| `color` | string | `"#000000"` | ロールカラー（HEXカラーコード） |
| `hoist` | boolean | `false` | メンバー一覧で別枠表示するか |
| `mentionable` | boolean | `false` | メンション可能か |
| `permissions` | integer | `0` | Discord 権限ビットフラグ |
| `position` | integer | - | カテゴリ内の順序（大きいほど上。0 以下もありうる）。全体の順序は「ロールの並び順」で導く |
| `category_id` | string \| null | `null` | 所属するカテゴリID |
| `is_our_bot` | boolean | `false` | アプリケーション用 Bot 自身のロールか |
| `membership_type` | string \| null | `null` | 会員種別のロールなら種別名（`member` / `sub_user` / `obog` / `pre_member` / `admin`）。環境変数のロール ID から決める。GET でだけ返し、保存では使わない |
| `bot_manageable` | boolean | `false` | Bot が操作できるロールか（下の「Bot が操作できるロールの判定」）。GET でだけ返し、保存では使わない |
| `bot_movable` | boolean | `false` | Bot が並び替えられるロールか（同上）。GET でだけ返し、保存では使わない |
| `is_locked` | boolean | `false` | Bot の最上位ロール以上のロールか（下の「ロールの並び順」）。GET でだけ返し、保存では使わない |

---

## GET `/api/v1/manifest`

DB に保存されている宣言型ロールマニフェスト（全カテゴリ、全ロール、メンバー割当）を取得します。

* **認可レベル**: `Member`（`member`, `sub_user`, `obog`, `admin`）
* **リクエストヘッダー**:
  ```http
  Authorization: Bearer <SUPABASE_JWT_TOKEN>
  ```
* **リクエストボディ**: なし

### レスポンス (200 OK)
```json
{
  "categories": [
    {
      "id": "cat_1",
      "name": "役職",
      "display_order": 0,
      "is_collapsed": false,
      "permissions": 0,
      "is_restricted": true
    }
  ],
  "roles": [
    {
      "role_id": "123456789012345678",
      "name": "代表",
      "color": "#FFD700",
      "hoist": true,
      "mentionable": true,
      "permissions": 8,
      "position": 50,
      "category_id": "cat_1",
      "is_our_bot": false,
      "membership_type": null,
      "bot_manageable": true,
      "bot_movable": true,
      "is_locked": false
    }
  ],
  "bot_permissions": 268435456,
  "role_assignments": {
    "123456789012345678": ["discord_user_id_1", "discord_user_id_2"]
  }
}
```

### ロールの並び順（#327）

`roles` は、次の規則で上から並べて返します。全体の順序は保存せず、カテゴリの順番から導きます。push と `POST /api/v1/roles/self-create` も同じ規則を使います（`backend/app/core/role_order.py` の `sort_roles`。画面は `roleOrder.ts` の `sortRoles`）。

1. Bot の最上位ロール以上のロール（`is_locked: true`）: `position` の降順
2. カテゴリに属するロール: カテゴリの `display_order` の昇順、カテゴリ内は `position` の降順
3. 未分類のロール: `position` の降順

`position` が同じロールは名前、ID の順に、`display_order` が同じカテゴリも名前、ID の順に並べます。`is_locked` は push のときに Discord に合わせて更新します（[roles.md](roles.md)）。

### Bot が操作できるロールの判定（#213）

Discord のロールと Bot のメンバー情報を読み、push・`POST /api/v1/roles/self-batch` と同じ基準で判定します。画面では位置を比べず、この結果だけを使います。

- `bot_manageable`: Bot メンバーが持つ最上位のロールより下にあり、managed ロールでも `@everyone` でもないロールなら `true`。画面での編集・削除・割当に使う。
- `bot_movable`: Bot メンバーが持つ最上位のロールより下にあり、`@everyone` でないロールなら `true`。画面での並び替えとカテゴリの変更に使う。managed ロールは編集できないが、push の並び替えの対象になるため、Bot より下なら `true` になる。
- Discord にないロール（保存前の新規ロールなど）は、push で作られるため、どちらも `true`。ただし会員種別のロールは push で作り直さない（#322）ため、どちらも `false`。
- `bot_permissions`: Bot の実効権限（`@everyone` と、Bot メンバーが持つ全ロールの権限の和）。管理画面で、Bot が持たない権限を選べないようにするために使う。
- 判定の結果は Backend で 30 秒間使い回し、同時に来た取得は 1 回にまとめます（多くの人が同時に開いても、Discord のレート制限にかからないようにするため）。Discord で Bot のロールや位置を直接変えたときは、反映まで最大 30 秒かかります。push の後は取得し直します。特定できなかった結果は使い回しません。
- Discord から 5 秒以内に取得できない場合と、Bot の最上位のロールを特定できない場合は、すべてのロールを `bot_manageable: false`・`bot_movable: false`、`bot_permissions: null` で返す（200）。画面はロールの操作を無効にし、理由を表示する。

---

## PUT `/api/v1/manifest`

マニフェストを一括置換保存します。

* **認可レベル**: `Admin`（管理者のみ）
* **リクエストヘッダー**:
  ```http
  Authorization: Bearer <SUPABASE_JWT_TOKEN>
  ```
* **リクエストボディ**:
```json
{
  "categories": [ ... ],
  "roles": [ ... ],
  "role_assignments": {
    "role_id_1": ["user_id_1"]
  },
  "sub_account_owners": { "user_id_1": "owner_user_id" }
}
```

`sub_account_owners` は、sub垢 を新しく付ける人がいるときだけ必要です（「サブアカウントの持ち主」を参照）。

### レスポンス (200 OK)
保存された `Manifest` オブジェクトが返却されます。

### エラーレスポンス
- `400 Bad Request`: 会員種別として成り立たない割当を保存しようとした場合（「会員種別のロールの割当」を参照）、またはロール数が上限を超える場合（「ロール数の上限」を参照。Discord に問い合わせずに返します）
- `403 Forbidden`: Discord で直接付け外しするロールの割当を変更しようとした場合（「Discord で直接付け外しするロール」を参照）
- `500 Internal Server Error`: 割当を保存するときに `DISCORD_TOKEN` が設定されていない場合
- `502 Bad Gateway`: 割当を保存するときに、Discord からロール一覧・Bot のメンバー情報を取得できなかった場合（何も保存しません。`code` は `discord_unavailable`）

`400` / `403` / `502` の `detail` は `{"code": "<種類>", "message": "<説明>"}` の形です（#251）。画面は `code` で文言を出し分けます（`message` は表示しません）。`code` によっては、原因の ID を示す項目が加わります（下の表。#263）。同じステータスを返す認可エラー（admin でない場合の `403` など）の `detail` は文字列のままです。

| `code` | ステータス | 意味 | 追加の項目 |
|---|---|---|---|
| `membership_assignment_invalid` | 400 | 会員種別として成り立たない割当 | `discord_id`（原因のメンバー）、`membership_types`（原因の種別の配列）、`reason`（「会員種別のロールの割当」を参照） |
| `protected_role_assignment` | 403 | Discord で直接付け外しするロールの割当の変更 | `role_id`（原因のロール） |
| `role_limit_exceeded` | 400 | 保存後のロール数が上限を超える（「ロール数の上限」を参照。#235） | `limit`（上限の値） |
| `discord_unavailable` | 502 | Discord からロールの情報を取得できない | なし |

---

## PATCH `/api/v1/manifest`

マニフェストの差分のみを保存します（パフォーマンス最適化・ドラッグ＆ドロップ用）。

* **認可レベル**: `Admin`（管理者のみ）
* **リクエストヘッダー**:
  ```http
  Authorization: Bearer <SUPABASE_JWT_TOKEN>
  ```
* **リクエストボディ**:
```json
{
  "upsert_categories": [
    {
      "id": "cat_new",
      "name": "新カテゴリ",
      "display_order": 1,
      "is_collapsed": false,
      "permissions": 0,
      "is_restricted": false
    }
  ],
  "delete_category_ids": ["cat_old"],
  "upsert_roles": [
    {
      "role_id": "role_id_1",
      "name": "更新後ロール名",
      "color": "#00FF00",
      "hoist": false,
      "mentionable": false,
      "permissions": 0,
      "position": 10,
      "category_id": "cat_new",
      "is_our_bot": false
    }
  ],
  "delete_role_ids": [],
  "role_assignment_changes": {
    "role_id_1": { "added": ["user_id_1"], "removed": ["user_id_2"] }
  },
  "sub_account_owners": { "user_id_1": "owner_user_id" }
}
```

`sub_account_owners` は、sub垢 を新しく付ける人がいるときだけ必要です（「サブアカウントの持ち主」を参照）。

### 割当の差分（`role_assignment_changes`、#228）

ロール ID ごとに、追加・削除するメンバーの Discord ID だけを送ります。

| フィールド | 型 | デフォルト | 説明 |
| :--- | :--- | :--- | :--- |
| `added` | string[] | `[]` | 割当を追加するメンバー（すでに割り当て済みなら何もしない） |
| `removed` | string[] | `[]` | 割当を削除するメンバー（割り当てられていなければ何もしない） |

- 送っていないメンバーの割当は変更しません。画面を開いた後に別の経路（self-batch・入会フロー・別の管理者の保存など）で付いた割当は、管理者の保存で外れません。
- `added` / `removed` がどちらも空のロールは何も変更しません（Discord への問い合わせの要否にも含めません）。
- 同じ ID を同じ配列に複数回指定した場合は 1 回分として扱います。
- 同じメンバーを同じロールの `added` と `removed` の両方に指定した場合は `400 Bad Request`（`code` は `assignment_change_conflict`）を返し、何も保存しません。
- 監査ログ（`target_type = 'role_assignment'`）には、実際に追加・削除したメンバーだけを記録します。

> **破壊的変更（#228）:** 以前の `upsert_role_assignments`（ロールごとに変更後の全メンバーを送り、その一覧に置き換える形式）は廃止しました。PATCH のリクエストボディに知らない項目（`upsert_role_assignments` を含む）があると `422 Unprocessable Entity` を返し、何も保存しません。全件の置き換えが必要な場合は `PUT /api/v1/manifest` の `role_assignments` を使います。

### レスポンス (200 OK)
```json
{
  "ok": true
}
```

### エラーレスポンス
- `400 Bad Request`: 会員種別として成り立たない割当を保存しようとした場合（「会員種別のロールの割当」を参照）、同じメンバーを同じロールの `added` と `removed` の両方に指定した場合（Discord に問い合わせずに返します）、または保存後のロール数が上限を超える場合（「ロール数の上限」を参照）
- `403 Forbidden`: Discord で直接付け外しするロールの割当を変更しようとした場合（「Discord で直接付け外しするロール」を参照）
- `422 Unprocessable Entity`: リクエストボディの形式が正しくない場合（廃止した `upsert_role_assignments` などの知らない項目を含む場合も含む）
- `500 Internal Server Error`: 割当を保存するときに `DISCORD_TOKEN` が設定されていない場合
- `502 Bad Gateway`: 割当を保存するときに、Discord からロール一覧・Bot のメンバー情報を取得できなかった場合（何も保存しません。`code` は `discord_unavailable`）

`400` / `403` / `502` の `detail` は `{"code": "<種類>", "message": "<説明>"}` の形です（#251）。画面は `code` で文言を出し分けます（`message` は表示しません）。`code` によっては、原因の ID を示す項目が加わります（下の表。#263）。同じステータスを返す認可エラー（admin でない場合の `403` など）の `detail` は文字列のままです。

| `code` | ステータス | 意味 | 追加の項目 |
|---|---|---|---|
| `membership_assignment_invalid` | 400 | 会員種別として成り立たない割当 | `discord_id`（原因のメンバー）、`membership_types`（原因の種別の配列）、`reason`（「会員種別のロールの割当」を参照） |
| `assignment_change_conflict` | 400 | 同じメンバーを同じロールの `added` と `removed` の両方に指定した（#228） | `role_id`（原因のロール）、`discord_id`（原因のメンバー） |
| `protected_role_assignment` | 403 | Discord で直接付け外しするロールの割当の変更 | `role_id`（原因のロール） |
| `role_limit_exceeded` | 400 | 保存後のロール数が上限を超える（「ロール数の上限」を参照。#235） | `limit`（上限の値） |
| `discord_unavailable` | 502 | Discord からロールの情報を取得できない | なし |

`assignment_change_conflict` で原因が複数ある場合は、ロール ID・Discord ID の順で最初の 1 件だけを返します。`detail` の例: `{"code": "assignment_change_conflict", "message": "ロール <role_id> で、<Discord ID> を追加と削除の両方に指定しています", "role_id": "<role_id>", "discord_id": "<Discord ID>"}`

---

## 会員種別のロールの割当（PUT / PATCH 共通、#251）

会員種別のロール（環境変数 `MEMBER_ROLE_IDS` / `SUB_USER_ROLE_IDS` / `OBOG_ROLE_IDS` / `PRE_MEMBER_ROLE_ID` で指定したロール）の割当を保存すると、`user_memberships`（会員種別。認可の判定に使う）も同じトランザクションで更新します。

- 割当が実際に変わった人の、変わった種別の行だけを追加・削除します。割当を変えていない人の行は変更しません。
- 新しく追加する行の `assigned_by` は、保存した管理者の Discord ID です。既存の行の `assigned_by` / `assigned_at` は変更しません。
- `admin` の行は保存では変更しません（admin ロールは Discord で直接付け外しし、`POST /api/v1/roles/members/sync` で取り込みます）。
- 変更は監査ログ（`role_audit_logs`、`target_type = 'membership'`）に同じトランザクションで記録します。
- `member` と `obog` の両方を失った人に紐づくサブアカウント（`owner_discord_id` がその人の行）は、`sub_user` の行と sub垢 ロールの割当も同じトランザクションで削除します（#343）。`member` から `obog` への付け替えでは外しません。持ち主の指定が必須になる前（#364）に管理画面で sub垢 を付けた、本アカウントとの対応がない人は対象外です。
  - 行がなくても、`member` か `obog` のロールの割当が残っている人のサブアカウントは外しません。
  - `MEMBER_ROLE_IDS` / `OBOG_ROLE_IDS` / `SUB_USER_ROLE_IDS` のどれかが未設定の場合は、サブアカウントを外さず、Backend のログに警告を出します（退会と付け替えを区別できない、または sub垢 の割当を外せないため）。設定した後に自動では外れないので、管理画面で sub垢 を外してください。

次の状態になる保存は `400 Bad Request` を返し、何も保存しません（マニフェストの変更も含めてロールバックします）。判定は、その種別のロールの割当が変わった人だけに行います。

| 条件 | `detail.message` の例 |
|---|---|
| 1 つの種別に複数のロールを設定している場合（例: `MEMBER_ROLE_IDS` に 2 つ）に、その一部だけを持つ状態にする | `"<Discord ID>: 会員種別 'member' のロールは、すべて付けるか、すべて外してください"` |
| `member` / `sub_user` / `obog` / `pre_member` のうち、2 つ以上のロールを同時に持つ状態にする（`obog` との組は #368 から） | `"<Discord ID>: 会員種別 'member' と 'sub_user' のロールを同時に付けることはできません"` |

`detail` には、原因の ID を示す項目も入ります（#263）。原因が複数ある場合は、最初に見つかった 1 件だけを返します。

| 項目 | 内容 |
|---|---|
| `discord_id` | 原因のメンバーの Discord ID |
| `membership_types` | 原因の種別の配列（`reason` が `partial` なら 1 件、`exclusive` なら 2 件） |
| `reason` | `partial`（種別のロールの一部だけを持つ状態になる）/ `exclusive`（同時に持てない種別を持つ状態になる）/ 「サブアカウントの持ち主」の表の値 |

`detail` の例: `{"code": "membership_assignment_invalid", "message": "<Discord ID>: 会員種別 'member' と 'sub_user' のロールを同時に付けることはできません", "discord_id": "<Discord ID>", "membership_types": ["member", "sub_user"], "reason": "exclusive"}`

画面は、これらの ID から読み込み済みのメンバー一覧・ロール一覧で名前を引き、Frontend の固定文言に埋めて表示します（一覧にない場合は ID を表示します）。氏名・ユーザー名はレスポンスに含めません（[logging-and-errors.md](../../logging-and-errors.md) §3.2）。

既存のデータで、すでに 2 つを持っている人については、どちらかを外す保存はできます。

種別を変えるときは、今の種別を外すのと、新しい種別を付けるのを、同じ保存で行います（例: OB/OG の人を会員に戻すときは、`obog` を外して `member` を付ける）。

### サブアカウントの持ち主（`sub_account_owners`、#364）

`sub_user` の行がない人に sub垢 を付ける保存では、`sub_account_owners`（サブアカウントの Discord ID → 持ち主の Discord ID）で持ち主を指定します。持ち主は `sub_user` の行の `owner_discord_id` に入れ、監査ログの `after` にも残します（招待での登録と同じ形）。

次の場合は `400 Bad Request`（`code` は `membership_assignment_invalid`）を返し、何も保存しません。`discord_id` はサブアカウント側の ID、`membership_types` は `["sub_user"]` です。

| `reason` | 条件 |
|---|---|
| `owner_required` | 持ち主の指定がない |
| `owner_not_eligible` | 持ち主が、保存後の状態で `member` でも `obog` でもない、サブアカウントである、または本人である |
| `owner_limit_reached` | 持ち主のサブアカウントが上限（`SUB_ACCOUNT_LIMIT`。1 つ）を超える |
| `has_member_records` | サブアカウントにする人に、取り消していない支払いの記録（`payments`）か学生情報（`student_profiles`）がある |
| `former_account` | 別のアカウントに統合した、前のアカウント（#429）に、会員種別のロールを付けようとした（sub垢 以外も対象） |

- すでに `sub_user` の行がある人の分と、sub垢 を付けない人の分は使いません（エラーにもしません）。
- 持ち主を変えるときは、sub垢 をいったん外して保存してから、付け直します。

同時に持てない組の判定では、保存で割当が変わる種別は保存後の割当で、変わらない種別は割当または `user_memberships` の行で、その種別を持つかを判断します（行だけあり割当がない人に、同時に持てない種別を付けさせないため）。会員種別のロールの割当を送る保存は、トランザクションの最初に、会員種別を変える全経路（保存・`/members/member/add`・本会員化）で共通のアドバイザリーロックを取り、これらの経路と直列化します（[db.md](../../db.md) の `user_memberships`。#264）。

注意点:
- 保存によって OB/OG（obog の行があり member の行がない状態）になった人からは、学年のロール（[student.md](student.md) の対応表にあるもの）の割当も外します。Discord には次の push で反映します（#352）。学部学科のロールは残します。Bot が操作できない学年のロールは、push で外れないため割当も残します（#418）。
- `SUB_USER_ROLE_IDS` / `OBOG_ROLE_IDS` が未設定の場合、そのロールは一般ロールとして扱い、種別の更新も上の判定も行いません。
- 既存のデータで member と sub垢 の両方の割当を持つ人の sub垢 だけを外すと、member の割当が残ります。この状態で push すると Discord の member ロールが残るため、先に member の割当を外してください（#251 段階 6 より前は、sync で member の行も作られていました）（既存データの整理は `python -m app.scripts.fix_membership_assignments`。[backend.md](../../backend.md) の「保守用スクリプト」）。
- 管理画面は、PATCH で追加・削除したメンバーだけを送ります（#228）。画面を開いたあとに別の経路（入会フロー・`/members/member/add` など）で割当が増えた人は、管理者がそのロールを保存しても外れず、会員種別も失効しません。`PUT` は送った一覧に置き換えるため、送らなかった人の割当は外れます。

---

## ロール数の上限（PUT / PATCH 共通、#235）

Discord にはサーバーあたりのロール数の上限があります（250 個と推定。公式ドキュメントでの確認は未実施）。保存後のマニフェスト（`role_manifests`）のロール数が `DISCORD_GUILD_ROLE_LIMIT`（`backend/app/core/config.py`。250）を超える保存は `400 Bad Request`（`code` は `role_limit_exceeded`）を返し、何も保存しません（割当の変更も含めてロールバックします）。push の段階で初めて失敗が分かることを防ぐためです。

- PUT: 送った `roles` の件数（`role_id` の重複は 1 件）で判定します。
- PATCH: `upsert_roles` があるときだけ、同じトランザクションの中で削除・UPSERT の後に件数を数えます。保存前より件数が増えない保存（既存ロールの編集、同数の削除と追加など）は、上限を超えていても拒否しません。
- 上限は管理者の保存と member のロール作成（[roles API](roles.md) の self-create。上限は 230）で別に設けています。PUT / PATCH は member のロール作成と同じロックを取らないため、両者を同時に実行すると、まれに上限を 1 件程度超えることがあります（push で Discord の上限に達した場合は、push のレスポンスの `role_limit_reached` で分かります）。

`detail` の例: `{"code": "role_limit_exceeded", "message": "追加するとロール数が上限（250 個）を超えるため、ロールを追加できません", "limit": 250}`

---

## Discord で直接付け外しするロール（PUT / PATCH 共通、#251）

Bot が操作できないロール（Bot の最上位ロール以上のロール、managed ロール、`@everyone`）は Discord で直接付け外しします。admin ロールと、Bot に付けるロールが該当します。これらのロールの割当が**実際に変わる**保存は `403 Forbidden` を返し、何も保存しません（マニフェストの変更も含めてロールバックします）。割当が変わらない場合（PUT で送った一覧が保存済みの一覧と同じ場合、PATCH で追加済みのメンバーを `added`・割り当てのないメンバーを `removed` に指定した場合）は拒否しません。

- 判定には、push と同じく Discord のロール一覧と Bot のメンバー情報を使います（`_manageable_role_ids`）。Bot の最上位ロールを特定できない場合は、Discord のすべてのロールを対象にします。
- 割当を含む保存のときだけ Discord に問い合わせます（PUT は `role_assignments` が空、PATCH は `role_assignment_changes` のすべてのロールで `added` / `removed` が空なら問い合わせません）。
- Discord にないロール（仮 ID `draft-…` の新規ロールなど）は対象にしません。

`detail` の例: `{"code": "protected_role_assignment", "message": "ロール <role_id> は Discord で直接付け外しするロールのため、割当を変更できません", "role_id": "<role_id>"}`

`role_id` は原因のロールの ID です（#263）。原因が複数ある場合は、最初に見つかった 1 件だけを返します。
