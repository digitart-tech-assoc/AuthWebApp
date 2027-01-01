# ロール操作 API 仕様 (`/api/v1/roles`)

本ドキュメントは、Discord ロールの取得、Discord への同期（Push）、セルフロール付与・解除・作成、権限変更に関する API 仕様です。

ロール定義とロール割り当ては DB（`role_manifests` / `role_member_assignments`）を Desired State とし、Discord への反映は Push で行います。Discord 側で直接変更した内容は、次回の Push で DB の状態に戻ります。ただし、下の表の ③（Bot が操作できないロール）は Push の対象外で、Discord で直接付け外しします。`POST /members/sync` で、③ の割り当てを `role_member_assignments` に取り込みます（#239）。`user_memberships` に取り込むのは admin だけです。ほかの会員種別（①）は取り込まず、Discord との差分を返すだけです（#251）。

ロールは次の 3 つに分け、区分ごとに正とするデータを 1 つにします（#251）。

| 区分 | 対象 | 正 | 変更の入口 | Discord への反映 |
|---|---|---|---|---|
| ① 会員種別 | member / sub垢 / OBOG / pre-member | `user_memberships` | 管理画面の割当の保存（[マニフェスト API](manifest.md)）、入会フロー | push、Bot の reconcile |
| ② 一般ロール | ゲーム・スキルなど | `role_member_assignments` | 管理画面の割当の保存、self-batch | push |
| ③ Discord 管理 | admin ロール、Bot に付けるロール（Bot より上のロール・managed ロール） | Discord | Discord で直接操作する | なし（`POST /members/sync` で割当を `role_member_assignments` に、admin は `user_memberships` にも取り込む。admin の変更は Bot の通知と定期的な照合でも取り込む。#252・#404） |

① のロールの割当を管理画面で保存すると、`user_memberships` も同じトランザクションで更新します。

---

## POST `/api/v1/roles/push`

DB のマニフェスト（`role_manifests`）を Desired State として読み、Discord サーバーのロールへ適用（作成・更新・削除・並び順調整）します。続けて、DB のロール割り当て（`role_member_assignments`）と Discord 上のメンバーのロールの差分を反映し、最後に Discord Bot へ reconcile（同期）を依頼します。

* **認可レベル**: `Admin`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**: なし（DB のマニフェストを読むため、ロール定義は送りません）

### レスポンス (200 OK)
```json
{
  "ok": true,
  "guild_id": "1488327535132413974",
  "updated": 2,
  "created": 1,
  "deleted": 0,
  "reordered": 1,
  "skipped_managed": 1,
  "assigned_adds": 3,
  "assigned_removes": 1,
  "skipped_members": 0,
  "bot_reconciled": true,
  "role_limit_reached": false,
  "missing_membership_types": [],
  "errors": []
}
```

| 項目 | 説明 |
|---|---|
| `ok` | `errors` が空のとき `true` |
| `guild_id` | 対象のギルド ID |
| `updated` | 定義を更新したロールの数（変更がないロールは数えない） |
| `created` | Discord に新しく作成したロールの数（Discord で消えていたため作り直したロールを含む） |
| `deleted` | マニフェストにないため Discord から削除したロールの数（managed ロールと `@everyone` は削除しない） |
| `reordered` | 並び順が変わったロールの数。push 前の Discord の並び順と比べ、ほかのロールとの相対的な順序が変わったロールを数える（1 件を別の位置へ移動した場合は、ほかのロールの `position` の値が変わっても `1`）。今回作成したロールは `created` で数えるため含めない。並び替えのリクエストは変更の有無にかかわらず毎回送る。並び替えに失敗した場合は `0` |
| `skipped_managed` | managed ロールまたは `@everyone` のため更新しなかったロールの数 |
| `assigned_adds` | メンバーに付与したロールの延べ数 |
| `assigned_removes` | メンバーから解除したロールの延べ数 |
| `skipped_members` | ギルド外のため割り当て反映をスキップしたユーザー数。割り当てはDBに保持し、削除しない |
| `bot_reconciled` | Discord Bot への reconcile の依頼が成功したか |
| `role_limit_reached` | Discord のロール数の上限（Discord のエラーコード `30005`）により、ロールを作成できなかったか（#235）。`true` のとき、`errors` の該当の項目は `Failed to create role <role_id> (Discord guild role limit reached)` になる |
| `missing_membership_types` | DB にあるロールが Discord にないため反映できなかった会員種別（`admin` / `member` / `obog` / `sub_user` / `pre_member`）の配列（#377）。1 つの種別で複数のロールがなくても 1 つにまとめる。なければ空の配列。管理画面は、この値があるときに原因と、ID の更新が終わるまで保存しないことを案内する |
| `errors` | 失敗した操作の内容（文字列の配列）。対象の ID・件数・HTTP ステータス（ステータスがない場合は例外の型名）のみを含み、例外メッセージや Discord の応答本文は含めない（詳細は Backend のログに出す） |

### エラーレスポンス
* 一部の操作（ロールの作成・更新・削除・並び替え、メンバーへの割り当て）が失敗しても、処理は続けて HTTP 200 を返します。この場合 `ok` は `false` になり、`errors` に失敗内容が入ります。
* `500 Internal Server Error`: `DISCORD_TOKEN` が設定されていない場合。
* `502 Bad Gateway`: 処理の開始時に Discord からロール一覧を取得できなかった場合（`"Failed to fetch roles from Discord"`）。この場合、Discord には何も反映しません。
* `409 Conflict`: 別の push を実行中の場合（#180）。`detail` は `{"code": "push_in_progress", "message": "Another push is in progress"}` です。Discord にも DB にも何も反映しません。

### 処理時間と同時実行
* 差分のあるメンバーが多いと、レート制限の待ち時間のため、処理に数分かかることがあります。
* 呼び出し元が先に切断しても、Backend の処理は最後まで続きます。
* 同時に実行できる push は 1 つです（#180）。並行すると 429 が増え、Discord の無効リクエスト数の上限に近づくためです。実行中かどうかは Backend のメモリ上に持つため、Backend を複数のプロセスやレプリカで動かす場合は、別の方法に変える必要があります。
* Frontend の `POST /api/roles/push` は、Node.js の `fetch` の既定により、Backend の応答を 300 秒までしか待ちません。結果を受け取れなかったときは `502` と `detail.code` = `push_result_unknown` を返し、画面は「反映が続いている可能性がある」と案内します。
* 実際にかかった時間は、監査ログ（`role_audit_logs`）から確認できます。変更を記録した時刻の差のため、最初の変更までの時間と、変更がなかった push は含みません。

```sql
SELECT request_id, min(occurred_at) AS started_at, max(occurred_at) - min(occurred_at) AS duration,
       count(*) FILTER (WHERE target_type = 'member_roles') AS members
FROM role_audit_logs
WHERE operation = 'push'
GROUP BY request_id
ORDER BY duration DESC
LIMIT 20;
```

### 新規ロールの作成の通知
新規ロールを作成すると、Backend が Bot として、環境変数 `DISCORD_SYSTEM_MEMBER_CHANNEL_ID` のチャンネルにメッセージを投稿します。`POST /api/v1/roles/self-create` でも同じ通知を行います。

* 文面は `backend/app/core/constants.py` の `ROLE_CREATED_MESSAGE` で定義します。Embed は使わず、通常のメッセージとして投稿します。
* 作成したロールをメンションします。@silent と同じフラグ（`SUPPRESS_NOTIFICATIONS`）を付けるため、プッシュ通知・デスクトップ通知は出ません。割り当ての反映後に投稿するため、作成と同時に付与されたメンバーはメンションの対象になります。
* push で対象になるのは、メンバーが自分で付けられるロール（`is_restricted: false` かつ予約カテゴリ以外のカテゴリにあり、`permissions` が `0`）だけです。Discord で消えていたため作り直したロールは、新規ロールではないため通知しません。複数作成した場合は 1 通にまとめます（50 個を超える分は次のメッセージに分けます）。
* `DISCORD_SYSTEM_MEMBER_CHANNEL_ID` が未設定の場合は投稿しません。投稿に失敗した場合は警告ログだけを残し、レスポンス（`ok`・`errors` を含む）は変えません。

### Discord への反映方式
* **ロール定義**: マニフェストにないロールの削除を先に行い、そのあとでロールの作成・更新を行います（#235）。ロール数が Discord の上限ちょうどのときに、1 つ削除して 1 つ追加する保存を、削除前の作成が上限（`30005`）で失敗せずに反映するためです。
  * マニフェストにあって Discord にないロールは作成し、DB のロール ID（`role_manifests` / `role_member_assignments`）を作成したロールの ID に置き換えます。仮 ID（`draft-…`）の新規ロールも、Discord で直接削除されたロールも同じです。同じ push の中で並び替えと割り当ても反映するため、作り直したロールは元のメンバーに付きます（#322）。
  * 会員種別のロール（`ADMIN_ROLE_IDS` / `MEMBER_ROLE_IDS` / `OBOG_ROLE_IDS` / `SUB_USER_ROLE_IDS` / `PRE_MEMBER_ROLE_ID` で指定したロール）が Discord にない場合は作り直しません。作り直すと環境変数の ID と一致しなくなるためです。`errors` に `Failed to create role <role_id> (membership role is missing in Discord; restore it and update the role ID settings)` が入り、`ok` は `false` になります。Discord でロールを作り直し、環境変数と DB のロール ID を新しい ID に更新してください。DB にないロールは push で削除されるため、更新が終わるまで push しないでください。開いたままの管理画面は古いロール ID を持っており、そのまま保存すると DB に古い ID の行が復活することがあるため、更新が終わったら画面を再読み込みしてください。ロール数も上限に達している場合（`role_limit_reached` が `true`）は、そのままではロールを作り直せないため、先に Discord で直接、不要なロールを削除して枠を空けます。直接削除したロールはマニフェストに残っていると push で作り直されるため、ID の更新が終わったら、マニフェストからも削除して push してください。
* **基準値の保存**: ロール定義の反映後、Discord に反映できた（DB と一致している）ロールの値を `role_push_baselines` に保存します（#323）。更新や削除に失敗したロールは、前の基準値を変えません。Discord で直接行われた変更がまだ残っていて、次の push で失われるため、次の保存でももう一度知らせます。保存に失敗した場合はエラーログだけを残し、push を続けます。
* **並び順**: [マニフェスト API の「ロールの並び順」](manifest.md#ロールの並び順327)で導いた順序を、下から `1..N` の `position` にして送ります。
  * push の最初に、Bot の最上位ロール以上のロール（`is_locked`）を Discord に合わせて更新します（#327）。Bot はこれらのロールを動かせないため、順序も Discord に合わせます。Bot より下に移ったロールは、属するカテゴリの末尾に入れます。変わった行は監査ログに記録します。
  * Bot の最上位ロールを特定できない場合は、保存済みの `is_locked` のまま続けます。
* **メンバーのロール割り当て**: DB の割り当てと Discord 上の現在のロールの差分をメンバーごとにまとめて反映します。
  * 各メンバーへの反映の直前に、そのメンバーの DB の割り当てを読み直して差分を計算し直します。push の途中で self-batch などにより変わった割り当てを、開始時の DB の情報で巻き戻さないためです。読み直したあと反映するまでの短い間に割り当てが変わった場合は、巻き戻ることがあります。
  * 差分が 1 件だけのメンバーは、ほかのロールに触れない `PUT` / `DELETE /guilds/{guild_id}/members/{user_id}/roles/{role_id}` で反映します。
  * 差分が 2 件以上のメンバーは、直前に `GET /guilds/{guild_id}/members/{user_id}` で現在のロールを取り直して差分を計算し直し、1 回の `PATCH /guilds/{guild_id}/members/{user_id}` で反映します。push の途中で付与・解除されたロールを、開始時の情報で上書きしないためです。
  * 設定後のロール一覧は Discord 上の現在のロールを元に組み立てるため、managed ロールなど差分の対象外のロールは外れません。
  * managed ロール、Bot メンバーが持つ最上位ロール以上の位置にあるロール、push で削除したロールは差分の対象外です。判定にはBot統合ロールではなく、Botメンバーが実際に持つロールを使います。Botメンバーまたは基準ロールを特定できない場合は、誤操作を防ぐため全ロールの割り当てをスキップします。並び替え後のロール一覧の取得に失敗した場合は、push 開始時のロール一覧で判定します。
  * 対象メンバーがサーバーにいない（404）場合はスキップし、`errors` には含めません。
  * Discordから取得したギルドメンバーに含まれない割り当てはDiscord APIへ送信せず、`skipped_members` に人数を返します。DBの割り当ては自動削除しません。
  * 権限不足（403）の場合は、そのメンバーの差分がすべて反映されないため `errors` に記録します（Discord ID は含めません）。
  * その他の失敗は、そのメンバーの Discord ID・差分の件数・HTTP ステータス（ステータスがない場合は例外の型名）を `errors` に記録し、次のメンバーへ進みます（例: `"Failed to update roles for 123456789012345678 (+1/-0): DiscordAPIError HTTP 500"`）。
* **レート制限（429）**: Discord から `429 Too Many Requests` を受けた場合は、レスポンスの `retry_after`（なければ `Retry-After` ヘッダー）の秒数だけ待って再試行します。再試行は最大 3 回、1 回の待ち時間は最大 10 秒です（`backend/app/core/config.py` の `DISCORD_RATE_LIMIT_MAX_RETRIES` / `DISCORD_RATE_LIMIT_MAX_WAIT`）。上限を超えた場合は失敗として `errors` に記録します。
  * メンバーのロール割り当ての反映中に上限を超えた場合は、続けて送っても 429 を重ねるだけで、Discord の無効リクエスト数の上限（超えると IP 単位で一時的に遮断される）に近づくため、残りのメンバーへの反映を打ち切ります。`errors` には反映できなかった残りの人数を記録します（Discord ID は含めません）。時間をおいて push をやり直してください。
  * 429 を受ける前でも、応答の `X-RateLimit-Remaining` が 0 であれば `X-RateLimit-Reset-After` の秒数（最大 10 秒）だけ待ってから次のリクエストを送ります。この待機は、同じバケットへ続けて送るとき（push のロールの作成・更新・削除とメンバーへの割り当て、`GET /api/v1/members/pre_member/list` の人数分のメンバー情報の取得）だけ行います。最後のメンバーへの反映の後と、1 回だけ呼ぶ API（self-batch、本会員登録など）では待ちません。
  * 429 の警告ログでは、URL 内の ID を `:id` に置き換えます。

---

## GET `/api/v1/roles/push/preview`

push すると失われる、Discord で直接行われたロールの変更を返します（#323）。DB も Discord も変更しません。ロール管理の保存前と、進級・卒業の反映前（`/members/year-end`）の確認ダイアログに表示するために使います。push は、この API の結果に関わらず実行できます。

* **認可レベル**: `Admin`

### レスポンス (200 OK)
```json
{
  "changed": [{ "role_id": "1111", "name": "advisor", "discord": { "permissions": 8 } }],
  "added": [{ "role_id": "2222", "name": "イベント" }],
  "removed": [{ "role_id": "3333", "name": "ゲーム", "recreated": true }]
}
```

| フィールド | 説明 |
|---|---|
| `changed` | 最後に反映できた push の後に Discord で変更され、DB の値とも違うロール。`discord` には、変わったフィールド（`name` / `color` / `hoist` / `mentionable` / `permissions`）の Discord の値だけが入る |
| `added` | Discord で作成され、DB にないロール（push で削除される） |
| `removed` | Discord で削除されたロール。`recreated` が `false` のロール（会員種別）は、push で作り直されない |

* 最後に push した値は `role_push_baselines` から読みます。記録がないロールは DB の値と比べます。
* 並び順の変更は対象外です。managed ロール、`@everyone`、Bot の最上位ロール以上のロールは、Bot が変更・削除できないため `changed` / `added` に含めません。Bot より上かどうかは、DB の `is_locked` ではなく Discord の今の位置で判定します。Bot の最上位ロールを特定できない場合は、見落とさないよう除かずに返します。
* Discord からロールを取得できない場合は 502 を返します。

---

## POST `/api/v1/roles/self-batch`

ログインメンバーが、自分自身のロールを一括で付与・解除（バッチ更新）します。
Discord REST API のメンバーロール更新（`PATCH /guilds/{guild_id}/members/{user_id}`）および DB の割り当て更新を 1 回のリクエストでアトミックに適用します。

* **認可レベル**: `Member`（`member`, `sub_user`, `obog`, `admin`）
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**:
```json
{
  "roles_to_add": ["123456789012345678"],
  "roles_to_remove": ["234567890123456789"]
}
```
※ `roles_to_add` と `roles_to_remove` はそれぞれ最大50件まで指定可能です。

### レスポンス (200 OK)
```json
{
  "ok": true,
  "discord_id": "123456789012345678",
  "added": ["123456789012345678"],
  "removed": ["234567890123456789"]
}
```
変更がなかった場合:
```json
{
  "ok": true,
  "added": [],
  "removed": [],
  "detail": "変更点はありませんでした"
}
```

### バリデーション & エラーレスポンス
- `400 Bad Request`:
  - 同一ロールが `roles_to_add` と `roles_to_remove` の両方に指定されている場合
  - Discord ID が特定できない場合
- `403 Forbidden`（ホワイトリスト方式。判定は DB のマニフェストを正とする）:
  - 会員種別のロール（`MEMBER_ROLE_IDS` / `SUB_USER_ROLE_IDS` / `OBOG_ROLE_IDS` / `PRE_MEMBER_ROLE_ID` / `ADMIN_ROLE_IDS` で指定したロール）が含まれる場合。カテゴリや `permissions` の設定によらず拒否します（#251）。Discord には問い合わせません
  - カテゴリ未設定（`category_id: null`）のロールが含まれる場合
  - 付与・解除できるカテゴリ（マニフェストに存在し、`is_restricted: false` かつ予約カテゴリ以外）に属さないロールが含まれる場合
  - マニフェスト上の `permissions` が `0` 以外（Discord 権限付き）のロールが含まれる場合
  - 付与対象ロールに、Discord のチャンネル権限上書きで何らかの権限許可（`allow != 0`）が設定されている場合。上書き一覧を取得できない場合は `502` で更新を中止します。解除は許可します。
  - Discord のマネージドロール（Bot/連携用）または `@everyone` ロールが含まれる場合
  - Bot メンバーが持つ最上位ロール以上の位置にあるロールが含まれる場合。Bot メンバーまたは基準ロールを特定できない場合も、誤操作防止のため拒否します。
- `404 Not Found`:
  - 指定されたロールがマニフェストまたは Discord サーバー上に存在しない場合
  - ギルドメンバーが見つからない場合
- `500 Internal Server Error`:
  - DB更新失敗時。Discord 上のロール変更は元の状態に自動補償ロールバックされます。
- `502 Bad Gateway`:
  - Discord API との通信エラー。

### Discord API の呼び出し
- 検証用ロール一覧（`GET /guilds/{guild_id}/roles`）、対象メンバーの現在のロール（`GET /guilds/{guild_id}/members/{user_id}`）、Bot メンバーの現在のロール（`GET /guilds/{guild_id}/members/{bot_user_id}`）、付与時のチャンネル上書き一覧（`GET /guilds/{guild_id}/channels`）は互いに依存しないため、並列に取得します。解除のみの場合はチャンネル上書きを取得しません。その後、ロールを一括更新（`PATCH /guilds/{guild_id}/members/{user_id}`）します。
- チャンネル上書きの `type` がロールである項目について、`allow` が `0` 以外のロールはセルフ付与できません。Discord 側のチャンネル権限設定を DB のマニフェストには同期しないため、付与リクエストごとに Discord の現在値を検査します。`deny` のみが設定されたロールは付与できます。
- Bot 自身のユーザー ID（`GET /users/@me`）はプロセスの稼働中に初回だけ取得し、以降はメモリ上のキャッシュを使います。Bot の操作可能範囲は統合ロールではなく、Bot メンバーが実際に持つロールの最上位位置を基準に判定します。
- Bot メンバーまたはそのロール階層を特定できない場合は、セルフロール操作を拒否し、push の割り当て変更をすべてスキップします。
- 並列に取得しても、取得結果の判定順は「ロール一覧の取得失敗（502）→ Bot メンバー情報の取得失敗（502）→ ロールの 403 / 404 検証 → 付与時のチャンネル上書き一覧の取得失敗（502）→ チャンネル上書きによる 403 検証 → 対象メンバー情報の取得失敗（502）」です。解除のみの場合、チャンネル上書き一覧の取得・検証は行いません。

---

## POST `/api/v1/roles/self-create`

ログインメンバーが、セルフ付与できるカテゴリ（ゲーム・スキルなど）に Discord 権限なしのロールを作成し、自分に付与します。
作成したロールは作成者個人のものではなく、サーバー全体で共有されます。他のメンバーも `self-batch` で付与・解除できます。編集・削除・並び替えは管理者が `/roles` の管理画面から行います。

* **認可レベル**: `Member`（`member`, `sub_user`, `obog`, `admin`）
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**:
```json
{
  "name": "Minecraft",
  "color": "#3498DB",
  "category_id": "cat-game"
}
```

| 項目 | 説明 |
|---|---|
| `name` | ロール名。前後の空白を除いて 1〜100 文字（Discord の上限） |
| `color` | `#rrggbb` 形式の色 |
| `category_id` | 作成先のカテゴリ ID。`self-batch` で付与・解除できるカテゴリ（マニフェストに存在し、`is_restricted: false` かつ予約カテゴリ以外）に限る |

`permissions` / `hoist` / `mentionable` は受け付けず、Backend で `permissions = 0`・`hoist = false`・`mentionable = true`（管理画面の新規作成と同じ既定値）に固定します。

### レスポンス (200 OK)
```json
{
  "ok": true,
  "role": {
    "role_id": "123456789012345678",
    "name": "Minecraft",
    "color": "#3498DB",
    "permissions": 0,
    "position": 12,
    "category_id": "cat-game"
  },
  "assigned": true
}
```
* `assigned`: 作成者への付与（Discord と DB の両方）まで完了したか。`false` の場合もロールは作成済みのため、通常のセルフ付与で付与できます。

### 処理の流れ
1. DB のマニフェストを正として、カテゴリと同名ロールの有無、ロール数（「ロール数の上限」を参照）を検証します。
2. Discord にロールを作成します（`POST /guilds/{guild_id}/roles`）。Discord はロールを最下部に作るため、Bot の操作可能範囲に入ります。
3. Discord が返した実 ID で `role_manifests` に保存します。位置は選んだカテゴリの末尾です（下の「作成したロールの位置」を参照）。同名ロールとロール数の確認から保存までは、ロール作成同士で直列化します（`pg_advisory_xact_lock`）。
   * 保存に失敗した場合（同名ロールが直前に作られた場合、並行する作成でロール数が上限に達した場合を含む）は、作成した Discord のロールを削除します。
   * push はマニフェストにないロールを Discord から削除するため、Discord にだけロールが残ることはありません（削除にも失敗した場合は、次の push で削除されます）。
4. Discord のロールを、マニフェストで直上にあるロールのすぐ下へ動かします（`PATCH /guilds/{guild_id}/roles`）。送るのは `position` が変わるロールだけで、Bot の最上位ロール以上のロールは動かしません。
   * 失敗した場合や Bot のロール階層を特定できない場合は、警告ログを残して処理を続けます。Discord ではロールが最下部に残りますが、次の push でマニフェストの並び順が反映されます。この場合もレスポンスは成功時と同じです。
5. 作成者に付与します（`PUT /guilds/{guild_id}/members/{user_id}/roles/{role_id}` → `role_member_assignments`）。DB への保存に失敗した場合は Discord 側の付与を取り消し、`assigned: false` を返します。
6. ロールの作成を Discord のチャンネルに知らせます（push の「新規ロールの作成の通知」を参照）。付与に失敗した場合も知らせます。

作成するロールの ID は Discord が新しく発行するため、会員種別のロール（環境変数で指定した ID）にはなりません。そのため self-batch と違い、会員種別のロールかどうかは確認しません（#251）。会員種別の予約名のロールは作成できません（`409`）。

### 作成したロールの位置
管理画面の新規作成（[`admin-view.md`](../../pages/roles/admin-view.md)）と同じ規則です。

- 選んだカテゴリの末尾（そのカテゴリで最も下にあるロールのすぐ下）に入れます。
- `position` は、カテゴリ内の最小値より 1 小さい値にします（空のカテゴリでは 1）。全体の順序はカテゴリの順番から導くため、Bot のロールより上には入りません（#327）。
- 既存のロールの `position` は変えません。
- Discord では、マニフェストで上にあるロールのうち、Bot メンバーが持つ最上位のロールより下にある最も近いロールのすぐ下に置きます（なければ Bot のすぐ下）。Discord で直接 Bot より上に動かしたロールは基準にしません。

### ロール数の上限（#235）
Discord にはサーバーあたりのロール数の上限があります（250 個と推定。公式ドキュメントでの確認は未実施）。管理者が作成する分の枠を残すため、member が作成できるのはマニフェスト（`role_manifests`）のロール数が `ROLE_SELF_CREATE_TOTAL_LIMIT`（`backend/app/core/config.py`。230）未満のときだけです。

- マニフェストのロール数が `ROLE_SELF_CREATE_TOTAL_LIMIT` 以上の場合は、Discord に作成する前に `409` を返します。
- 保存時（手順 3）に、ロックの中で数え直します。並行する作成で上限に達していた場合は、作成した Discord のロールを削除して `409` を返します。
- Discord がロール数の上限（エラーコード `30005`）を返した場合も `409` を返します（`limit` は `DISCORD_GUILD_ROLE_LIMIT`）。

`detail` の例: `{"code": "role_limit_exceeded", "message": "追加するとロール数が上限（230 個）を超えるため、ロールを追加できません", "limit": 230}`

### バリデーション & エラーレスポンス
- `400 Bad Request`: Discord ID が特定できない場合
- `403 Forbidden`: 作成先のカテゴリが存在しない、または `self-batch` で扱えないカテゴリの場合
- `409 Conflict`: 次のいずれかの場合（どちらも大文字・小文字と前後の空白の違いは無視）
  - 同じ名前のロールがすでにある場合
  - 予約名の場合。会員種別と紛らわしい名前のロールを作らせないため、`backend/app/core/config.py` の `ADMIN_ROLE_NAMES` / `MEMBER_ROLE_NAMES` / `OBOG_ROLE_NAMES` / `SUB_USER_ROLE_NAMES` / `PRE_MEMBER_ROLE_NAME` に含まれる名前は作成できません（会員種別の判定はロール名ではなくロール ID で行うため、この名前のロールがあっても種別は付与されません）
  - ロール数が上限に達している場合（「ロール数の上限」を参照）。この場合だけ `detail` は `{"code": "role_limit_exceeded", ...}` の形で、それ以外の `409` の `detail` は文字列です。画面は `detail.code` で文言を出し分けます
- `422 Unprocessable Entity`: ロール名・色・カテゴリ ID の形式が正しくない場合
- `429 Too Many Requests`: Discord ID ごとに 10 分間に 5 回を超えて呼び出した場合（`backend/app/core/config.py` の `ROLE_SELF_CREATE_RATE_LIMIT` / `ROLE_SELF_CREATE_RATE_WINDOW_SECONDS`）。`Retry-After` ヘッダーに待ち秒数を返します。
- `500 Internal Server Error`:
  - `DISCORD_TOKEN` が設定されていない場合
  - DB への保存に失敗した場合。Discord に作成したロールは削除されます（削除にも失敗した場合は、その旨を `detail` に返します）。
- `502 Bad Gateway`: Discord へのロール作成に失敗した場合。DB には何も保存しません。

---

## GET `/api/v1/roles/lists`

`user_memberships` に登録されているメンバーの一覧を種別（`member` / `sub_user` / `admin` / `pre_member` / `obog`）ごとに取得します。各一覧は `assigned_at` の新しい順です。

* **認可レベル**: `Admin`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`

### レスポンス (200 OK)
```json
{
  "member_list": [
    {
      "discord_id": "123456789012345678",
      "assigned_by": null,
      "assigned_at": "2026-04-01T12:00:00+00:00"
    }
  ],
  "sub_user_list": [],
  "admin_list": [],
  "pre_member_list": [],
  "obog_list": []
}
```

---

## GET `/api/v1/roles/me/assignments`

ログイン中のユーザー自身に割り当てられたロールだけを取得します。ほかのユーザーのDiscord IDや割り当て情報は返しません。

* **認可レベル**: `Member`（`member`, `sub_user`, `obog`, `admin`）
* **レスポンス (200 OK)**:
```json
{
  "assignments": {
    "123456789012345678": ["123456789012345678"]
  }
}
```

## GET `/api/v1/roles/members`

保存済みのギルドメンバー一覧と、全ロールの割り当て情報を取得します。

* **認可レベル**: `Admin`

### レスポンス (200 OK)
```json
{
  "members": [
    {
      "user_id": "12345678912345678912",
      "username": "taro_yamada",
      "display_name": "山田太郎",
      "avatar": "avatar_hash"
    }
  ],
  "assignments": {
    "987654321098765432": ["123456789012345678"]
  }
}
```

---

## POST `/api/v1/roles/members/sync`

Discord のギルドメンバーを取り込み、admin の会員種別を Discord から同期します。ほかの会員種別（member / sub_user / obog / pre_member）は書き込まず、Discord との差分を返します（#251）。

同期時に Discord のギルドメンバーを全件取得し、同期対象のロールを持たないメンバー（Bot を含む）も含めた全員の名前・アイコンを `guild_members` に保存します。取得結果にいないユーザーはサーバーを退出したものとして、`guild_members` の行を同じトランザクションで削除します（#188）。`user_memberships` と `role_member_assignments` の行は、この削除では変わりません。同じトランザクションで、`discord_accounts` の名前・アイコン・参加日時も更新し、退出した人には `left_at` を入れます（行は消しません。#364）。

`user_memberships` の `admin` の行は、差分で同期します。Discord で admin ロールを持たなくなったユーザーの行だけを削除し、新しくロールを持ったユーザーの行だけを追加します。既存の行の `assigned_by` / `assigned_at` は変更しません。普段の admin ロールの変更は、Bot が検知して自動で取り込みます（[`POST /api/v1/members/internal/admin/sync`](members.md#post-apiv1membersinternaladminsync)。#252）。Bot の停止中などに取りこぼした変更も、Bot の起動時と 1 時間ごとの照合で取り込みます（[`POST /api/v1/members/internal/admin/reconcile`](members.md#post-apiv1membersinternaladminreconcile)。#404）。すぐに反映したいときは、この同期を使います。

`member` / `sub_user` / `obog` / `pre_member` の行は変更しません。これらは `user_memberships` を正とし、管理画面の割当の保存（[マニフェスト API](manifest.md) の「会員種別のロールの割当」）で変更します。sync で書き込むと、push が失敗して Discord にロールが残っているときに、失効した行が復活するためです。代わりに、種別ごとの差分をレスポンスの `diff` で返します。

Bot が操作できないロール（Bot の最上位ロール以上の位置にあるロールと managed ロール。上の表の ③）は、割当（`role_member_assignments`）を Discord に合わせて差分で更新します（#239）。これらは push で反映しないため、同期しないと Discord で直接付け外しした結果とずれたままになるためです。
* 対象は `role_manifests` に登録済みのロールだけです。`@everyone` と仮 ID（`draft-…`）のロールは対象外です。
* 会員種別のロール（member / sub垢 / OBOG / pre-member）は、Bot の最上位ロール以上の位置にあっても対象外です。`user_memberships` を正とするため（#251）、割当だけを Discord に合わせると両者が食い違います。該当するロールがあるときは警告ログを出すので、Discord で Bot のロールの位置を見直してください。
* Bot が操作できるロールの割当は、Discord と違っていても変更しません（DB を正とし、push で反映します）。
* `user_memberships` と同じトランザクションで更新し、実際に変わった割当だけを監査ログ（`operation = 'members_sync'`、`target_type = 'role_assignment'`）に記録します。
* Bot メンバーの取得に失敗した場合など、Bot の最上位ロールを特定できないときは、割当を更新せずに警告ログを出します。`user_memberships` の同期は続けます。
* 結果は `assignment_sync` で返します。`role_ids` は割当を Discord に合わせたロール（変更がなかったロールを含む）、`added` / `removed` は追加・削除した割当の数です。割当を更新しなかった場合は `null` です。

種別の判定には、環境変数で設定したロール ID を使います（ロール名では判定しません。ロールをリネームしても判定は変わらず、予約名と同じ名前のロールがあっても種別は付与されません）。

| 種別 | 環境変数 | 必須 |
| :--- | :--- | :---: |
| `admin` | `ADMIN_ROLE_IDS` | ○ |
| `member` | `MEMBER_ROLE_IDS` | ○ |
| `pre_member` | `PRE_MEMBER_ROLE_ID` | ○ |
| `obog` | `OBOG_ROLE_IDS` | - |
| `sub_user` | `SUB_USER_ROLE_IDS` | - |

任意の種別の ID が未設定の場合、その種別は差分を計算せず（`diff` の値は `null`）、警告ログを出します。

`sub垢` と member の両方のロールを Discord で持つユーザーは、`member` の差分（`discord_only`）に含まれます。sync で書き込まなくなったため、#187 の「member から除外する」扱いはなくなりました。

Discord から取得したギルドメンバーが 0 件の場合は、取得に失敗したものとみなして同期を中止し、`502` を返します（`guild_members` / `discord_accounts` / `user_memberships` / `role_member_assignments` は変更しません）。

次の場合は同期を中止し、`400` を返します（`guild_members` / `discord_accounts` / `user_memberships` / `role_member_assignments` は変更しません）。
- 必須の種別のロール ID が設定されていない場合
- 設定したロール ID が Discord のロール一覧に存在しない場合（ロールの削除や ID の設定誤りのまま同期して、その種別の行を消さないため）

レスポンスの各一覧（`member_list` / `sub_user_list` / `admin_list` / `pre_member_list` / `obog_list`）には、同期後のその種別の全行が入ります。

`diff` には、`member` / `sub_user` / `obog` / `pre_member` ごとに次の Discord ID の一覧（昇順）が入ります。
- `discord_only`: Discord でその種別のロールを持つが、`user_memberships` に行がない
- `db_only`: `user_memberships` に行があるが、Discord でその種別のロールを持たない

差分を直すときは、管理画面でロールの割当を変更して保存し、push で Discord に反映します。

`operator_is_admin` は、同期後も操作者が admin か（同期後の `admin_list` に操作者の Discord ID が含まれるか）を表します。Discord で操作者の admin ロールが外れていた場合、同期は成功して `false` になり、以降の Admin の API は `403` になります（#210）。内部サービス（`SHARED_SECRET`）の呼び出しなど、操作者の Discord ID がない場合は `null` です。

* **認可レベル**: `Admin`
* **リクエストボディ**: なし（同期の対象は環境変数で設定した会員種別のロールで、リクエストでは指定しません）

### レスポンス (200 OK)
```json
{
  "ok": true,
  "guild_id": "123456789012345678",
  "member_list": [
    {
      "discord_id": "123456789012345678",
      "membership_type": "member",
      "assigned_by": null,
      "assigned_at": "2026-04-01T12:00:00+00:00",
      "created_at": "2026-04-01T12:00:00+00:00"
    }
  ],
  "sub_user_list": [],
  "admin_list": [],
  "pre_member_list": [],
  "obog_list": [],
  "diff": {
    "member": { "discord_only": [], "db_only": [] },
    "sub_user": { "discord_only": [], "db_only": [] },
    "obog": null,
    "pre_member": { "discord_only": ["234567890123456789"], "db_only": [] }
  },
  "assignment_sync": { "role_ids": ["345678901234567890"], "added": 0, "removed": 1 },
  "operator_is_admin": true
}
```
