# DB 設計（PostgreSQL / Supabase）

本ドキュメントは、**Digitart サークル認証システム** で使用されているデータベーススキーマ（テーブル、ビュー、インデックス、運用ルール）の公式仕様です。
スキーマの正本は Alembic（`backend/alembic/versions/`）です。適用の手順は [backend.md](backend.md) の「DB マイグレーション」を参照してください。

---

## 1. ロール・カテゴリ管理

### `role_categories`
Discord ロールをグループ化して画面上にアコーディオン表示するための論理カテゴリ。

```sql
CREATE TABLE role_categories (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  display_order INTEGER NOT NULL DEFAULT 0,
  is_collapsed BOOLEAN NOT NULL DEFAULT FALSE,
  permissions BIGINT DEFAULT 0,
  is_restricted BOOLEAN DEFAULT FALSE  -- 管理者のみ編集可能なカテゴリフラグ
);
```

### `role_manifests`
アプリケーションが宣言型（Desired State）で管理する Discord ロール定義。

```sql
CREATE TABLE role_manifests (
  role_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  color TEXT NOT NULL DEFAULT '#000000',
  hoist BOOLEAN NOT NULL DEFAULT FALSE,
  mentionable BOOLEAN NOT NULL DEFAULT FALSE,
  permissions BIGINT NOT NULL DEFAULT 0,
  position INTEGER NOT NULL,
  category_id TEXT REFERENCES role_categories(id) ON DELETE SET NULL,
  is_managed_by_app BOOLEAN NOT NULL DEFAULT TRUE,
  is_our_bot BOOLEAN DEFAULT FALSE,
  is_locked BOOLEAN NOT NULL DEFAULT FALSE, -- Bot の最上位ロール以上のロールか（#327）
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### `role_member_assignments`
ユーザーと Discord ロールの紐付け。

```sql
CREATE TABLE role_member_assignments (
  role_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  PRIMARY KEY (role_id, user_id)
);
```

### `role_assignments`
会員種別と admin 以外のロールの割当（Alembic `0026_role_assignments`、#369）。会員種別と admin のロールは保存せず、`memberships` と `discord_accounts` から計算します。

**移行の途中です。** 環境変数 `MEMBERSHIP_SOURCE` を `memberships` にしたときだけ、読み取りに使います（[backend.md](backend.md) の「会員種別の読み取り元の切り替え」）。書き込みは `role_member_assignments` を正とし、Backend は割当を変えるのと同じトランザクションで、このテーブルにも写します（`backend/app/db/role_assignment_repository.py`）。

```sql
CREATE TABLE role_assignments (
  role_id TEXT NOT NULL REFERENCES role_manifests(role_id) ON UPDATE CASCADE ON DELETE CASCADE,
  discord_id TEXT NOT NULL REFERENCES discord_accounts(discord_id) ON DELETE CASCADE,
  PRIMARY KEY (role_id, discord_id)
);
CREATE INDEX idx_role_assignments_discord_id ON role_assignments (discord_id);
```

- **会員種別と admin のロール:** どのロールが当たるかは環境変数（`MEMBER_ROLE_IDS` など）で決まるため、DB の制約では防げません。写す処理で除きます。環境変数を変えたら、`python -m app.scripts.sync_people --apply` で合わせます。
- **ロールの ID の変更と削除:** 連動して変わります。ロールを削除すると、`role_member_assignments` の割当も消し、だれの割当が消えたかを監査ログ（`role_assignment`）に残します。
- **以前の同名のテーブル:** 本番に、使っていない空のテーブルが残っていました。マイグレーションで、空であることを確かめてから消します。行があれば中止します。

### `dev_trial_snapshots`
開発環境で、自分のアカウントを使って本入会を試す間の、元の記録の保存先（Alembic `0027_dev_trial_snapshots`、#471。[api/v1/dev.md](api/v1/dev.md)）。元に戻すと行は消えます。本番の Backend は使いません。

```sql
CREATE TABLE dev_trial_snapshots (
  discord_id TEXT PRIMARY KEY,
  guild_id TEXT NOT NULL,
  discord_role_ids TEXT[] NOT NULL,
  records JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

- `records` は、テーブル名ごとの本人の行です。氏名などの個人情報を含みます。
- **退会した後の削除:** 元に戻さないまま退会した人の行は、`purge_withdrawn` で消します（#428）。
- 人や Discord ID の列を持つテーブルを足すときは、`backend/app/db/dev_trial_repository.py` の `_TABLES` に加えるかを決めます（`tests/test_dev_trial.py` が漏れを検出します）。

### `role_push_baselines`
最後に push で Discord に反映できたロールの値（基準値）。更新に失敗したロールの行は変えません。Discord の現在の値と比べ、Discord で直接変更されたロールを検出するために使います（Alembic `0014_role_push_baselines`、#323）。行は push のときに Backend だけが書き換えます。

```sql
CREATE TABLE role_push_baselines (
  role_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  color TEXT NOT NULL,
  hoist BOOLEAN NOT NULL,
  mentionable BOOLEAN NOT NULL,
  permissions BIGINT NOT NULL,
  pushed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### `role_audit_logs`
ロール定義・割り当ての変更履歴（監査ログ）。DB への変更と、Backend が Discord に加えた変更の両方を記録します（Alembic `0007_add_role_audit_logs`）。
保存するのは ID（Supabase UUID / Discord ID）とロール定義、進級・卒業の一括反映で変えた学年、入会費の支払い記録のメモと取り消しの理由（#349）で、メンバーの名前などの個人情報は保存しません（メモと理由は自由記述のため、入力欄に個人情報を書かないよう注意書きを出しています）。監査ログには閲覧用の API・画面がないため、Supabase の SQL エディタで確認します。

```sql
CREATE TABLE role_audit_logs (
  id               TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
  occurred_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  request_id       TEXT NOT NULL,   -- 1回の API 呼び出しで書いた行をまとめる ID（アプリのログの request_id と同じ）
  operation        TEXT NOT NULL,   -- 下の表を参照
  system           TEXT NOT NULL CHECK (system IN ('db', 'discord')),
  target_type      TEXT NOT NULL,   -- 下の表を参照
  target_id        TEXT NOT NULL,
  action           TEXT NOT NULL,   -- 下の表を参照
  before           JSONB,           -- 変更のあったフィールドだけ
  after            JSONB,
  actor_sub        TEXT,            -- Supabase UUID、'internal-service'、または 'maintenance-script'（保守用スクリプト）
  actor_discord_id TEXT             -- 操作した人の Discord ID（内部連携からの呼び出しでは NULL）
);
CREATE INDEX idx_role_audit_logs_target ON role_audit_logs (target_type, target_id, occurred_at DESC);
CREATE INDEX idx_role_audit_logs_occurred_at ON role_audit_logs (occurred_at DESC);
```

#### 値の定義

| カラム | 値 | 意味 |
|---|---|---|
| `operation` | `manifest_patch` | `PATCH /api/v1/manifest` |
| | `manifest_put` | `PUT /api/v1/manifest` |
| | `push` | `POST /api/v1/roles/push` |
| | `self_batch` | `POST /api/v1/roles/self-batch` |
| | `self_create` | `POST /api/v1/roles/self-create` |
| | `join_otp_verify` | `POST /api/v1/student/otp/verify`（#251 以前の記録のみ。現在は OTP 検証でロールの割当を変えないため記録しない） |
| | `student_profile` | `POST /api/v1/student/profile` |
| | `pre_member_register` | `POST /api/v1/members/pre_member/register`（Bot からの内部呼び出し） |
| | `pre_member_expire` | `POST /api/v1/members/pre_member/cleanup`（Bot からの内部呼び出し。仮会員の期限切れ。#426） |
| | `member_add` | `POST /api/v1/members/member/add` |
| | `payment_record` | `POST /api/v1/members/paid_invitation/register`（#349） |
| | `payment_cancel` | `POST /api/v1/members/paid_invitation/cancel`（#349） |
| | `members_sync` | `POST /api/v1/roles/members/sync`（Bot が操作できないロールの割当。#239） |
| | `admin_role_change` | `POST /api/v1/members/internal/admin/sync`（Bot からの内部呼び出し。#252） |
| | `admin_reconcile` | `POST /api/v1/members/internal/admin/reconcile`（Bot からの内部呼び出し。#404） |
| | `profile_role_backfill` | 保守用スクリプト `python -m app.scripts.sync_profile_roles --apply`（[backend.md](backend.md) の「保守用スクリプト」） |
| | `bot_member_join` | サーバー参加時に Discord Bot が付けたロール（`POST /api/v1/members/internal/role-audit-logs`。#229） |
| | `bot_reconcile` | Discord Bot の reconcile が付け外ししたロール（同上）。push から起動されたときは push と同じ `request_id` |
| | `membership_backfill` | 保守用スクリプト `python -m app.scripts.fix_membership_assignments --apply`（[backend.md](backend.md) の「保守用スクリプト」） |
| | `sub_account_register` | `POST /api/v1/sub-accounts/invites/accept`（サブアカウントの登録と、Discord のロールの更新） |
| | `year_end_apply` | `POST /api/v1/year-end/apply`（進級・卒業の一括反映。#358） |
| | `person_merge` | `POST /api/v1/members/merge`（アカウントを変えた人の統合。#429） |
| `system` | `db` | DB への変更 |
| | `discord` | Discord への変更 |
| `target_type` | `category` | `target_id` = カテゴリ ID |
| | `role` | `target_id` = ロール ID（ロール定義の変更） |
| | `role_assignment` | `target_id` = ロール ID（ロール単位で見た割り当ての変更。マニフェスト保存・メンバーの同期で使う） |
| | `member_roles` | `target_id` = Discord ユーザー ID（メンバー単位で見たロールの付け外し。push・self-batch・入会・pre-member 登録・本会員の承認（`member/add`）・保守用スクリプト・Discord Bot で使う） |
| | `membership` | `target_id` = Discord ユーザー ID（`user_memberships` の会員種別の追加・削除。マニフェスト保存・admin ロールの変更の取り込み・保守用スクリプトで使う） |
| | `paid_invitation` | `target_id` = 支払った人の Discord ユーザー ID（入会費の支払いの記録・取り消し。`member/add` で記録される場合も含む。#349） |
| | `student_profile` | `target_id` = Discord ユーザー ID（一括反映で上げた学年だけ。`before` と `after` は `{"grade": 3}` の形） |
| | `person` | `target_id` = `people.id`（アカウントを変えた人の統合。#429） |
| `action` | `create` / `update` / `delete` | 作成・更新・削除 |
| | `rename_id` | 仮 ID（`draft-…`）、または Discord で削除されたロールの古い ID を、push で作成したロールの ID に置き換え（#322） |
| | `reorder` | 並び順の変更 |
| | `rollback` | self-batch・self-create の DB 更新に失敗したため、Discord の変更を元に戻した（self-create では、作成したロールの削除と作成者への付与の取り消し） |

#### `before` / `after` の形式
- 値の形式は `fetch_manifest` / `fetch_guild_roles` の戻り値に合わせます（`permissions` は int、`color` は文字列）。Discord API に送る形式（`permissions` は str、`color` は int）ではありません。
- **DB 側の行:** 変更前と変更後の行を比べ、変わったフィールドだけを記録します。作成は `before` が NULL で `after` に全フィールド、削除は `before` に全フィールドで `after` が NULL です。
  - カテゴリの比較対象: `name`, `display_order`, `is_collapsed`, `permissions`, `is_restricted`
  - ロールの比較対象: `name`, `color`, `hoist`, `mentionable`, `permissions`, `position`, `category_id`, `is_our_bot`, `is_locked`
  - カテゴリを削除すると、属していたロールの `category_id` が `ON DELETE SET NULL` で NULL になります。これもロールの `update` として記録します。
- **Discord 側のロール更新の行:** Discord に実際に送ったフィールドだけを、`before` に Discord 側の変更前の値、`after` に DB の値で記録します。
- **Discord 側のロール作成・削除の行:** 作成は `after` に Discord の応答（`name`, `color`, `hoist`, `mentionable`, `permissions`, `position`）、削除は `before` に削除前の定義を記録します。
- **並び替え（`reorder`）の行:** ほかのロールとの相対的な順序が変わったロールだけを、1ロール1行で `{"position": <Discord 上の値>}` → `{"position": <送信した値>}` として記録します。ロールの作成・削除で `position` が一律にずれただけのロールは記録しません。
  - 対象は「順序を保ったまま残せる最大のロールの集まり（最長増加部分列）に含まれないロール」です。最長増加部分列が複数ある場合はそのうち1つを使うため、**どのロールが記録されるかは一意ではありません**（件数は push のレスポンスの `reordered` と一致します）。
- **割り当て（`role_assignment` / `member_roles`）:** 実際に追加・削除されたものだけを `after = {"added": [...], "removed": [...]}` で記録します（`before` は NULL）。
- **会員種別（`membership`）:** 実際に追加・削除された種別（`member` / `sub_user` / `obog` / `pre_member` / `admin`）だけを `after = {"added": [...], "removed": [...]}` で記録します（`before` は NULL。本アカウントとの対応がある `sub_user` の行を削除したときだけ `{"owner_discord_id": "<Discord ID>"}`。#343）。`sub_user` の行を持ち主つきで追加したときは、`after` に `owner_discord_id` も入れます（#345・#364）。`admin` を記録するのは `admin_role_change` と `admin_reconcile` だけで、`members_sync` による admin の追加・削除は記録しません。
- **入会費の支払い（`paid_invitation`）:** 記録（`create`）は `after = {"note": <メモ>}`。取り消し（`delete`）は、`before` に取り消した記録（`payment_id`, `note`, `assigned_by`, `assigned_at`。`payment_id` は #365 から）、`after` に `{"reason": <理由>}` を入れます（削除でも `after` を使います）。#349 より前の記録はありません。

#### `color` の表記
`color` は正規化していないため、大文字・小文字の表記が混ざります。
- DB 側の行は、保存された文字列のまま記録します（画面の色の候補が大文字のため、`#99AAB5` のような大文字を含むことがあります）。`#99AAB5` → `#99aab5` のような表記だけの変更も、DB の変更として記録されます。
- Discord 側の行は、`fetch_guild_roles` が返す小文字の `#rrggbb` で記録します。Discord への送信は色を数値にして比べるため、大文字・小文字だけが違う色は Discord 側の行に記録されません。

#### 記録のタイミングと失敗時の動作
- **DB への変更（`system = 'db'`）:** 変更と同じトランザクションで記録します。記録に失敗したら、その変更も失敗します。
  - 例外: `POST /api/v1/student/otp/verify` は、割り当ての更新（と記録）に失敗しても OTP 検証は成功として返します（従来どおり）。
  - `rename_id` の記録に失敗すると、DB のロールは元の ID（`draft-…` または古い ID）のまま残ります。次の push でロールが作り直され、前回作ったロール（DB にないロール）は削除されます。前回作ったロールの ID は、Discord 側の `create` の行から追えます。
- **Discord への変更（`system = 'discord'`）:** Discord API の呼び出しが成功するたびに、その場で記録します。記録に失敗しても元の処理は続け、Backend のログにエラーを出します。

#### 確認用の SQL

```sql
-- 直近の変更
SELECT occurred_at, operation, system, target_type, target_id, action, before, after, actor_sub
FROM role_audit_logs
ORDER BY occurred_at DESC
LIMIT 100;

-- 1回の push で書いた行（request_id は Backend のログの「role audit: request_id=...」から分かる）
SELECT occurred_at, system, target_type, target_id, action, before, after
FROM role_audit_logs
WHERE request_id = '<request_id>'
ORDER BY occurred_at;

-- 特定のロールの履歴（仮 ID のうちに保存した変更も含める）
-- 仮 ID のうちの変更は target_id = 'draft-…' で記録されるため、rename_id の行から仮 ID をたどる
WITH ids AS (
  SELECT '<role_id>' AS id
  UNION
  SELECT before->>'role_id'
  FROM role_audit_logs
  WHERE target_type = 'role' AND action = 'rename_id' AND target_id = '<role_id>'
)
SELECT occurred_at, operation, system, target_type, target_id, action, before, after, actor_sub
FROM role_audit_logs
WHERE target_type IN ('role', 'role_assignment') AND target_id IN (SELECT id FROM ids)
ORDER BY occurred_at;

-- push で Discord 側の権限を上書きした記録（Discord で直接変更された値が before に残る）
SELECT occurred_at, target_id, before->'permissions' AS discord_before, after->'permissions' AS db_value
FROM role_audit_logs
WHERE system = 'discord' AND operation = 'push' AND action = 'update' AND after ? 'permissions'
ORDER BY occurred_at DESC;
```

---

## 2. ユーザー・権限管理（RBAC）

### `users`
Supabase Auth のアカウント（UUID）と Discord アカウント（`discord_id`）を紐付ける基本テーブル。

```sql
CREATE TABLE users (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
  user_id TEXT UNIQUE NOT NULL,      -- Supabase auth.users の UUID
  discord_id TEXT UNIQUE,            -- Discord Snowflake ID
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now()
);
```

### `user_memberships`
ユーザーに付与されたメンバーシップ権限を管理するテーブル（`admin` は、ほかの種別と同時に持てる。それ以外の種別は 1 人 1 つ。#368）。
会員種別（`member` / `sub_user` / `obog` / `pre_member`）はこのテーブルを正とします。管理画面で種別のロールの割当を保存すると、同じトランザクションでこのテーブルも更新します（[マニフェスト API](api/v1/manifest.md) の「会員種別のロールの割当」）。`admin` の行は保存では変更せず、Bot からの通知（`POST /api/v1/members/internal/admin/sync`。#252）、Bot が起動時と定期的に頼む照合（`POST /api/v1/members/internal/admin/reconcile`。#404）、`POST /api/v1/roles/members/sync` で Discord から取り込みます。

会員種別を変える次の経路は、トランザクションの最初の文として共通のアドバイザリーロック（`pg_advisory_xact_lock(hashtext('membership'))`）を取り、互いに直列化します（#264）。同時に持てない種別（`admin` を除く種別は 1 人 1 つ。#368）の判定を、並行するほかの経路の変更が見えないまま通らないようにするためです。どの経路も「共通のロック → 割当・種別の行」の順にロックを取るため、経路の間でロックの順序が逆になりません。
- 管理画面の割当の保存（`PUT` / `PATCH /api/v1/manifest`）: 会員種別のロールの割当を送るときだけ
- `POST /api/v1/members/member/add`
- 本会員化（`POST /api/v1/student/profile` の新規入会）
- 仮入会の登録（`POST /api/v1/members/pre_member/register`。Bot が参加者ごとに呼ぶ。#276）

これらの経路は、デッドロック（`DeadlockDetected`）で失敗した場合にトランザクション全体を 1 回だけやり直します（`retry_on_deadlock`。WARNING ログには関数名だけを出します）。2 回目も失敗した場合は 500 になります（`pre_member/register` は 400）。
`POST /api/v1/roles/members/sync` と `POST /api/v1/members/internal/admin/sync`・`internal/admin/reconcile` はこのロックを取りません（`admin` は同時に持てない種別の判定に関わらないため）。これらの間は、Backend のプロセス内のロックで直列化します。会員種別のロールを含まない割当の保存（`PUT` / `PATCH`）同士が並行した場合のデッドロック（`replace_role_assignments` がロールを送られた順に行ロックするため）は、この対応の範囲外です（起きた場合も 1 回だけやり直します）。

```sql
CREATE TABLE user_memberships (
  discord_id TEXT NOT NULL,
  membership_type TEXT NOT NULL CHECK (membership_type IN ('member', 'admin', 'pre_member', 'obog', 'sub_user')),
  assigned_by TEXT,
  assigned_at TIMESTAMPTZ DEFAULT now(),
  created_at TIMESTAMPTZ DEFAULT now(),
  owner_discord_id TEXT, -- 本アカウントの Discord ID（#340）
  PRIMARY KEY (discord_id, membership_type),
  CONSTRAINT user_memberships_owner_check
    CHECK (owner_discord_id IS NULL OR (membership_type = 'sub_user' AND owner_discord_id <> discord_id))
);

CREATE INDEX idx_user_memberships_discord_id ON user_memberships (discord_id);
CREATE INDEX idx_user_memberships_membership_type ON user_memberships (membership_type);
CREATE INDEX idx_user_memberships_owner_discord_id ON user_memberships (owner_discord_id)
  WHERE owner_discord_id IS NOT NULL;
```

`owner_discord_id` は、サブアカウント側の `sub_user` の行にだけ入れます。1 つの本アカウントに複数のサブアカウントを紐づけられます。管理画面で sub垢 を付けるときも持ち主の指定が必須です（#364）。必須になる前に管理画面で付けた人は `NULL` です（本アカウントが分からないため）。管理画面の保存で本アカウントが `member` と `obog` の両方を失うと、紐づくサブアカウントの行と sub垢 の割当も削除します（#343）。

### `memberships`
会員種別の履歴（Alembic `0024_memberships`、#368）。`people` の人ごとに持ち、種別が変わっても行を残します。

**移行の途中です。** 環境変数 `MEMBERSHIP_SOURCE` を `memberships` にしたときだけ、権限の判定に使います（#369。[backend.md](backend.md) の「会員種別の読み取り元の切り替え」）。書き込みは `user_memberships` を正とし、Backend は種別を変えるのと同じトランザクションで、このテーブルも合わせます（`sync_people` から `backend/app/db/membership_history.py` を呼びます）。

```sql
CREATE TABLE memberships (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  person_id UUID NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
  status TEXT NOT NULL,                      -- pre_member / member / obog
  source TEXT NOT NULL,                      -- 始まった経路（下の表）
  granted_by TEXT,                           -- 操作した人の Discord ID（ない場合は Supabase のユーザー ID）
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ,                    -- 仮会員の期限。pre_member だけ
  ended_at TIMESTAMPTZ,                      -- NULL なら終了していない
  end_reason TEXT,                           -- 終わった経路（source と同じ値）
  CONSTRAINT memberships_status_check CHECK (status IN ('pre_member', 'member', 'obog')),
  CONSTRAINT memberships_expires_check CHECK (expires_at IS NULL OR status = 'pre_member'),
  CONSTRAINT memberships_ended_check CHECK ((ended_at IS NULL) = (end_reason IS NULL) AND ended_at >= started_at)
);

CREATE INDEX idx_memberships_person_id ON memberships (person_id);
-- 終了していない行は 1 人 1 つ
CREATE UNIQUE INDEX uq_memberships_active ON memberships (person_id) WHERE ended_at IS NULL;
```

| `source` / `end_reason` | 経路 |
|---|---|
| `join` | サーバーへの参加 |
| `registration` | 本入会の登録 |
| `member_add` | 会員管理の画面での本会員化 |
| `roles_save` | ロール管理の画面の保存 |
| `year_end` | 年度末の一括反映 |
| `sub_account` | サブアカウントの登録（参加したときの仮会員の履歴は、持ち主に移す） |
| `expired` | 仮会員の期限切れ |
| `merge` | アカウントを変えた人の統合（引き継がないほうの履歴を終える。#429） |
| `migration` / `sync` / `backfill` / `dev` | マイグレーション / `sync_people` などでの補正 / `fix_membership_assignments` / 開発用の切り替え |

- **サブアカウント:** 行を作りません。持ち主の種別から権限を求めます。
- **仮会員の期限（`expires_at`）:** 在学生は卒業予定年の 3 月 31 日、入学見込みの人は申請した年の 4 月 30 日、計算できない人は登録した年度の翌年度の 4 月 30 日です（日本時間のその日の終わり）。申請が後から結び付いたときは計算し直します。申請を削除しても、期限は変えません。
- **期限切れ:** 1 日 1 回の処理（[`POST /api/v1/members/pre_member/cleanup`](api/v1/members.md#post-apiv1memberspre_membercleanup)）が、期限が過ぎた人の `user_memberships` の行と pre-member ロールの割当を外し、この行も終えます（#426）。それまでの間、ビューでは権限なしになります。
- **退会した後の削除:** `purge_withdrawn` で、履歴を含めて消します（#428）。

### `account_app_roles`（VIEW）
`discord_accounts` と `memberships` から、アカウントごとの新しい権限を求めるビュー（#368）。`python -m app.scripts.compare_app_roles` で、今の権限との差を確認するために使います。Backend が権限を求めるときは、同じ規則の SQL（`backend/app/db/membership_source.py`）を使います。上から順に判定します。

| 条件 | `app_role` |
|---|---|
| サーバーに参加中で、`former` ではなく、`is_admin` が true | `admin` |
| サブアカウントで、持ち主が `member` か `obog` | `sub_user` |
| 本アカウントで、終了も期限切れもしていない `memberships` がある | その `status` |
| それ以外 | `none` |

### `sub_account_invites`
サブアカウントの招待リンク（Alembic `0012_sub_account_invites`、#339）。リンクのトークンそのものは保存せず、ハッシュだけを保存します。

```sql
CREATE TABLE sub_account_invites (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
  token_hash TEXT UNIQUE NOT NULL,
  issuer_discord_id TEXT NOT NULL,   -- 招待を発行した本アカウント
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ,               -- NULL なら未使用
  used_by_discord_id TEXT,           -- 登録したサブアカウント
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT sub_account_invites_used_check CHECK ((used_at IS NULL) = (used_by_discord_id IS NULL))
);

CREATE INDEX idx_sub_account_invites_issuer ON sub_account_invites (issuer_discord_id);
```

### `v_users_with_app_role`（VIEW）
`users` と `user_memberships` を結合し、`app_role` を動的に算出する PostgreSQL ビュー。Supabase の SQL エディタなどでの確認用で、アプリケーションのコードは参照しません（権限判定は「運用・セキュリティルール」を参照）。`sub_user` は `member` として表示します。
ビューは既定では所有者の権限で動き元テーブルの RLS を素通りするため、`security_invoker = on` を必ず指定する。

```sql
CREATE OR REPLACE VIEW v_users_with_app_role
WITH (security_invoker = on) AS
SELECT 
  u.id,
  u.user_id,
  u.discord_id,
  CASE 
    WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type = 'admin') THEN 'admin'
    WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type IN ('member','sub_user')) THEN 'member'
    WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type = 'obog') THEN 'obog'
    WHEN EXISTS (SELECT 1 FROM user_memberships WHERE discord_id = u.discord_id AND membership_type = 'pre_member') THEN 'pre_member'
    ELSE 'none'
  END AS app_role,
  u.created_at,
  u.updated_at
FROM users u;
```

### `payments`
入会費（部費）の支払いの記録（#365）。`people` の人ごとに持ち、取り消しても行を残します。

```sql
CREATE TABLE payments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  person_id UUID NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
  note TEXT,
  recorded_by TEXT, -- 記録した admin の Discord ID。ない場合は Supabase のユーザー ID
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  voided_by TEXT,   -- 取り消した admin の ID（recorded_by と同じ）
  voided_at TIMESTAMPTZ,
  void_reason TEXT,
  CONSTRAINT payments_void_check CHECK (voided_at IS NOT NULL OR (voided_by IS NULL AND void_reason IS NULL))
);
CREATE INDEX idx_payments_person_id ON payments (person_id);
-- 取り消していない支払いは、1 人 1 件まで
CREATE UNIQUE INDEX uq_payments_active ON payments (person_id) WHERE voided_at IS NULL;
```

- **支払い済みの判定:** 取り消していない行（`voided_at` が `NULL`）がある人を、支払い済みとします。入会費は入会時の 1 回だけのため、年度は持ちません。
- **サブアカウント:** 支払いは持ち主のものとして扱います。サブアカウントの Discord ID で調べても、持ち主の支払いが見つかります。取り消した支払いだけがある人をサブアカウントにすると、その記録は持ち主に移ります。
- **取り消し:** 取り消せるのは、記録した admin 本人だけです。本入会が済んだ人の記録は取り消せません。
- 記録と取り消しは、同じトランザクションで `role_audit_logs` にも残します（#349）。
- **退会した後:** 退会・失効した年度の 4 年後の年度末までは、誰の支払いかが分かる形で残します（メモと取り消しの理由は、退会の 14 日後以降に消します）。その後は `discord_accounts` の行を消し、誰のものか分からない行だけを残します（#428）。

### `paid_invitations`
`payments` に移す前の、支払いの記録のテーブル。**今は読み書きしません**（#365。#370 で削除します）。マイグレーションからデプロイまでの間に古いコードが書いた記録は、`python -m app.scripts.sync_people --apply` で `payments` に取り込みます（[backend.md](backend.md) の「保守用スクリプト」）。

```sql
CREATE TABLE paid_invitations (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
  discord_id TEXT UNIQUE NOT NULL,
  user_id TEXT,
  note TEXT,
  expires_at TIMESTAMPTZ,
  assigned_by TEXT,
  assigned_at TIMESTAMPTZ DEFAULT now(),
  created_at TIMESTAMPTZ DEFAULT now()
);
```

### `guild_members`
Discord サーバーに所属するメンバーのキャッシュ情報。`POST /api/v1/roles/members/sync` で全メンバーを保存し、サーバーを退出したユーザーの行は削除します（#188）。

```sql
CREATE TABLE guild_members (
  user_id TEXT PRIMARY KEY,
  username TEXT NOT NULL,
  display_name TEXT,
  avatar TEXT,
  updated_at TIMESTAMPTZ DEFAULT now()
);
```

### `people`・`discord_accounts`
会員を「人」の単位で持つためのテーブル（#364）。1 人が複数の Discord アカウント（本アカウント・サブアカウント）を持てます。

**移行の途中のため、支払い（`payments`）の人を求めるとき以外は、読み取りにまだ使いません。** `user_memberships` などの今のテーブルを正とし、Backend は今のテーブルを変えるのと同じトランザクションで、この 2 つも合わせます（`backend/app/db/people_repository.py`）。

```sql
CREATE TABLE people (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  withdrawn_at TIMESTAMPTZ -- 退会、または仮会員の失効の日時。再入会したら NULL に戻す
);

CREATE TABLE discord_accounts (
  discord_id TEXT PRIMARY KEY,
  person_id UUID REFERENCES people(id) ON DELETE RESTRICT,
  account_type TEXT NOT NULL DEFAULT 'main' CHECK (account_type IN ('main', 'sub', 'former')),
  is_admin BOOLEAN NOT NULL DEFAULT FALSE,
  username TEXT,
  display_name TEXT,
  avatar TEXT,
  joined_at TIMESTAMPTZ, -- サーバーに参加した日時。参加したことがなければ NULL
  left_at TIMESTAMPTZ,   -- サーバーを退出した日時。戻ってきたら NULL に戻す
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT discord_accounts_sub_person_check CHECK (account_type <> 'sub' OR person_id IS NOT NULL),
  CONSTRAINT discord_accounts_left_check CHECK (left_at IS NULL OR joined_at IS NOT NULL)
);
CREATE INDEX idx_discord_accounts_person_id ON discord_accounts (person_id);
-- サーバーに参加中の本アカウントは、1 人 1 つまで
CREATE UNIQUE INDEX uq_discord_accounts_active_main ON discord_accounts (person_id)
  WHERE account_type = 'main' AND joined_at IS NOT NULL AND left_at IS NULL;
```

- **人を作るとき:** 会員種別（`member` / `obog` / `pre_member`）・学生情報・支払い・申請のどれかがある Discord ID に、1 人ずつ作ります（支払いは、記録するときに作ります）。ログインしただけの人・Bot・`admin` だけの人は、`person_id` が `NULL` です。
- **サブアカウント:** `user_memberships.owner_discord_id` の人に結び付け、`account_type` を `sub` にします。参加したときに作られた人は、アカウントがなくなるため消します。サブアカウントでなくなると `main` に戻し、`person_id` を `NULL` にします（申請などの記録がある人には、新しい人を作ります）。持ち主が会員のままなら、退会にはしません。持ち主の分からない既存の `sub_user` は、`main` のまま `person_id` を `NULL` にします。
- **`former`:** 別のアカウントに統合した、前のアカウントです（#429。[person-merge.md](api/v1/person-merge.md)）。統合先と同じ人に結び付けたまま残します。サーバーに戻ってきても `former` のままで、会員種別とロールは付けません。
- **退会と退出の違い:** 会員種別を失うと `people.withdrawn_at` に、サーバーを抜けると `discord_accounts.left_at` に日時が入ります。サーバーを抜けただけでは退会にしません。
- **退会した後の削除:** `python -m app.scripts.purge_withdrawn` で、`withdrawn_at` から 14 日たった人の登録情報を消します（#428。[backend.md](backend.md) の「保守用スクリプト」）。この 2 つのテーブルでは名前とアイコンを空にし、保存期限を過ぎたら `discord_accounts` の行も消します。`people` の行は残します。
- **`joined_at` と `left_at` の更新:** 参加はすぐに、退出は次の「Discord から同期」で反映します。移行のときは仮の日時が入り、最初の同期で、参加中の人の `joined_at` が Discord の参加日時に変わります。

今のテーブルとの食い違いは、`python -m app.scripts.sync_people` で確認・補正できます（[backend.md](backend.md) の「保守用スクリプト」）。

---

## 3. 入会申請・学生認証（OTP）・アンケート

### `student_profiles`
在学生および本入会メンバーの学生プロフィール情報。

```sql
CREATE TABLE student_profiles (
  id TEXT PRIMARY KEY,
  discord_id TEXT UNIQUE NOT NULL,
  student_number TEXT NOT NULL,
  name TEXT NOT NULL,
  furigana TEXT NOT NULL,
  department TEXT NOT NULL,
  gender TEXT,
  phone TEXT NOT NULL,
  email_aoyama TEXT NOT NULL DEFAULT '',
  email_verified BOOLEAN NOT NULL DEFAULT FALSE,
  email_verified_at TIMESTAMPTZ,
  otp_verified BOOLEAN NOT NULL DEFAULT FALSE,
  otp_verified_at TIMESTAMPTZ,
  profile_submitted_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  grade SMALLINT CHECK (grade BETWEEN 1 AND 4),  -- 学年。NULL は未設定（#350）
  person_id UUID UNIQUE REFERENCES people(id) ON DELETE RESTRICT, -- 本人（#366）
  CONSTRAINT ck_student_profiles_student_number CHECK (student_number ~ '^([Aa]?[0-9]{7}|[1234S][A-Za-z0-9]{7})$')
);

CREATE INDEX idx_student_profiles_student_number ON student_profiles (student_number);
CREATE UNIQUE INDEX uq_student_profiles_student_number ON student_profiles (upper(student_number));  -- #366
CREATE INDEX idx_student_profiles_created_at ON student_profiles (created_at);
```

* `email_verified` / `email_verified_at`: `email_aoyama` の所有を OTP で確認したかどうかと、その日時。会員が学生番号を変えるときは OTP を必須にする（#359）。OTP を確認せずにメールアドレスが変わる更新では、`FALSE` / `NULL` に戻す（[student.md](api/v1/student.md)）。#360 より前に保存された行は、確認していなくても `TRUE` の場合がある。
* `grade`: 課程の中での学年（修士 1 年も `1`）。課程は `student_number` の先頭の文字で区別する。学生番号からの計算と上書きの条件は [student.md](api/v1/student.md) を参照。毎年 4 月の進級では変わらない（#353 で扱う）。

### `join_requests`
入学見込み生や外部からの問い合わせ・仮入会リクエスト情報。

```sql
CREATE TABLE join_requests (
  id TEXT PRIMARY KEY,               -- UUID
  email TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  form_type TEXT NOT NULL,           -- prospective-student, contact 等
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified')),
  metadata JSON,                     -- フォーム固有の追加項目（アンケートの回答、入学予定年度など）
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  discord_id TEXT,                   -- 結び付いた Discord アカウント（#347）
  discord_linked_at TIMESTAMPTZ,
  link_token_hash TEXT UNIQUE,       -- 結び付け用の使い切りトークンのハッシュ
  link_token_expires_at TIMESTAMPTZ,
  person_id UUID REFERENCES people(id) ON DELETE RESTRICT, -- 申請した人（#366）。分からなければ NULL
  student_id TEXT,                   -- 学生番号（在学生向けフォーム）
  department TEXT,                   -- 学部学科（入学予定者向けフォーム）
  src TEXT,                          -- 流入元のコード
  pending_application JSON           -- 認証待ちの再申請の内容
);

CREATE INDEX idx_join_requests_email ON join_requests (email);
CREATE UNIQUE INDEX uq_join_requests_email_lower ON join_requests (lower(email));
CREATE INDEX idx_join_requests_status ON join_requests (status);
CREATE INDEX idx_join_requests_discord_id ON join_requests (discord_id) WHERE discord_id IS NOT NULL;
CREATE INDEX idx_join_requests_person_id ON join_requests (person_id);
```

* `status`: 申請時は `pending`。OTP の認証に成功すると `verified` にする。
* `student_id`・`department`・`src`: 画面から `metadata` で送られた値を、保存するときに列に分ける（#366）。それより前の申請は `metadata` にも同じキーが残っている（#370 で消す）。列の値が正しい。
* `email`: 小文字にして保存する。
* `pending_application`: 認証済みの申請に同じメールアドレスから再申請があったとき、認証されるまで新しい申請内容（`{name, form_type, metadata}`）を置いておく。認証に成功すると反映して `NULL` に戻す（[join.md](api/v1/join.md#同じメールアドレスからの再申請)）。

* `discord_id`: 「Discord で参加」で認可した人の Discord ID。招待リンクから参加した人と、#347 より前の申請は `NULL`。1 つの Discord アカウントが、メールアドレスの違う複数の申請に結び付くことがある。
* `person_id`: `discord_id` のアカウントの人。`discord_id` がなければ、認証済み（`verified`）の申請のメールと、確認済み（`email_verified`）のプロフィールの大学メールが一致する人。同じメールの人が 2 人以上いるときと、一致しないときは `NULL`。申請・プロフィールのどちらかでメールを確認したときに埋める。
* `link_token_hash`: 認証に成功した人に渡すトークンの SHA-256。期限は 15 分で、使うと `NULL` に戻す（[join.md](api/v1/join.md#post-apiv1joindiscord)）。

### `email_verifications`
メール認証用のワンタイムパスワード（OTP）。仮入会と、本入会・学生番号の変更で共通です（Alembic `0025_email_verifications`、#367）。発行と検証は `backend/app/db/email_verification_repository.py` にまとめています。

```sql
CREATE TABLE email_verifications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  join_request_id TEXT REFERENCES join_requests(id) ON DELETE CASCADE,  -- 仮入会の申請
  person_id UUID REFERENCES people(id) ON DELETE CASCADE,               -- 本入会・学生番号の変更をする人
  email TEXT NOT NULL,               -- コードの宛先
  code_hash TEXT NOT NULL,           -- bcrypt でハッシュ化したコード
  attempt_count INTEGER NOT NULL DEFAULT 0,
  expires_at TIMESTAMPTZ NOT NULL,
  verified_at TIMESTAMPTZ,           -- NULL なら未認証
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT email_verifications_target_check CHECK (num_nonnulls(join_request_id, person_id) = 1)
);

CREATE INDEX idx_email_verifications_join_request_id ON email_verifications (join_request_id);
CREATE INDEX idx_email_verifications_person_id ON email_verifications (person_id);
```

- **対象:** 申請か人の、どちらか一方だけを入れます。人のいないアカウントにコードを送るときは、人を作ります。
- **使うコード:** 対象ごとに、最新のものだけです。認証が済んだコードをもう一度使うと、仮入会ではエラーに、本入会では認証済みになります。
- **有効期限:** 仮入会は 15 分、本入会と学生番号の変更は 10 分です。誤ったコードを 5 回入力すると、その時点で失効します。
- **サブアカウント:** サブアカウントに登録して前の人が消えるときは、持ち主の人に移します。
- **退会した後の削除:** `purge_withdrawn` で消します（#428）。申請のコードは、申請と一緒に消えます。
- **切り替え:** 古いテーブルからは、発行済みのコードも認証の結果も移しません。デプロイの前にコードを受け取った人と、大学メールを認証してプロフィールをまだ保存していない人は、認証をやり直します。マイグレーションを先に適用し、利用の少ない時間にデプロイしてください。

### `otp_codes`
仮入会のコードの、`email_verifications` に移す前のテーブル。**今は読み書きしません**（#367。#370 で削除します）。

```sql
CREATE TABLE otp_codes (
  id TEXT PRIMARY KEY,               -- UUID
  join_request_id TEXT NOT NULL REFERENCES join_requests(id) ON DELETE CASCADE,
  code_hash TEXT NOT NULL,           -- ハッシュ化されたコード
  expires_at TIMESTAMPTZ NOT NULL,
  verified_at TIMESTAMPTZ,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_otp_codes_join_request_id ON otp_codes (join_request_id);
CREATE INDEX idx_otp_codes_expires_at ON otp_codes (expires_at);
```

### `otp_records`
本入会のコードの、`email_verifications` に移す前のテーブル。**今は書き込みません**（#367。#370 で削除します）。退会した人の削除（`purge_withdrawn`）でだけ、認証済みのメールの確認と行の削除に使います。

```sql
CREATE TABLE otp_records (
  id TEXT PRIMARY KEY,
  discord_id TEXT NOT NULL,
  email_aoyama TEXT NOT NULL,
  code TEXT NOT NULL,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  verified BOOLEAN NOT NULL DEFAULT FALSE,
  verified_at TIMESTAMPTZ,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_otp_records_discord_id ON otp_records (discord_id);
CREATE INDEX idx_otp_records_expires_at ON otp_records (expires_at);
```

### `member_survey_responses`
本入会時に回答されたサークル活動や認知経路に関するアンケートデータ。

```sql
CREATE TABLE member_survey_responses (
  id BIGSERIAL PRIMARY KEY,
  profile_id TEXT REFERENCES student_profiles(id) ON DELETE SET NULL,
  student_number TEXT NOT NULL,
  join_request_id TEXT,              -- 照合した仮入会の申請の id（外部キーではない）
  digitart_channels JSONB NOT NULL DEFAULT '[]'::jsonb,
  digitart_channels_other TEXT,
  circle_search_channels JSONB NOT NULL DEFAULT '[]'::jsonb,
  circle_search_other TEXT,
  discord_invite_source TEXT,
  discord_invite_other TEXT,
  interested_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
  interested_fields_other TEXT,
  motivations JSONB NOT NULL DEFAULT '[]'::jsonb,
  motivations_other TEXT,
  raw_payload JSONB,
  -- 以下は 2027 年度版（#310、Alembic 0009）から
  survey_version TEXT NOT NULL,      -- 設問の版（例: 2027-v1）
  match_method TEXT CHECK (match_method IS NULL OR match_method IN ('email', 'name_department', 'none')), -- 仮入会の申請との照合の方法
  answers JSONB NOT NULL,            -- 設問キーごとの回答（版ごとの定義は docs/api/v1/survey.md）
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  person_id UUID REFERENCES people(id) ON DELETE RESTRICT,  -- 回答した人（#366）
  CONSTRAINT uq_member_survey_person_version UNIQUE (person_id, survey_version)  -- 1 人・1 版につき 1 件
);

CREATE INDEX idx_member_survey_student_number ON member_survey_responses(student_number);
CREATE INDEX idx_member_survey_created_at ON member_survey_responses(created_at);
CREATE INDEX idx_member_survey_version ON member_survey_responses(survey_version);
```

- 回答は `answers` に設問キーごとに入れる。2026 年度の回答も、#366 で `answers` に移して版を `2026-v1` にした。設問ごとの列（`digitart_channels` など）と `raw_payload` は使わない（元の値が残っている。#370 で削除する）。設問を変えるときは版を上げるだけで、列は追加しない。集計では必ず `survey_version` で絞る
- 照合した仮入会の申請の id は `join_request_id` 列に入れる
- 回答者は `person_id` で表す。回答はプロフィールの登録より前に保存されるため、`profile_id` と `student_number` は、登録済みの人が答え直したときしか入らない。2026 年度の 48 件は、本人を特定できないため `person_id` が `NULL`

### `pre_member_removal_log`
仮会員の期限切れの記録。`expired_at` は期限、`source_flow` は登録した経路（`user_memberships.assigned_by`。分からなければ `NULL`）です。

```sql
CREATE TABLE pre_member_removal_log (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
  discord_id TEXT NOT NULL,
  source_flow TEXT,
  expired_at TIMESTAMPTZ,
  removed_at TIMESTAMPTZ DEFAULT now(),
  reason TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);
```

### `year_end_rounds`
3 月の進級・卒業の確認（#353）。1 行が 1 年度で、管理者が確認を始めると作ります。

```sql
CREATE TABLE year_end_rounds (
  fiscal_year SMALLINT PRIMARY KEY,  -- 終わる年度（2027 年 3 月に行うなら 2026）
  closes_on   DATE NOT NULL,         -- 回答の締め切りの日（日本時間のその日の終わりまで）
  started_by  TEXT,                  -- 始めた admin の Discord ID（ない場合は Supabase のユーザー ID）
  started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  notice_message_id   TEXT,          -- 投稿したお知らせのメッセージ ID（未投稿なら NULL）
  question_message_id TEXT,          -- 投稿した回答ボタンのメッセージ ID（未投稿なら NULL）
  posting_at          TIMESTAMPTZ    -- 投稿中の印。同時の投稿を防ぐ
);
```

### `year_end_responses`
進級・卒業の確認の対象者と回答。値の意味は [year-end.md](api/v1/year-end.md) を参照。

```sql
CREATE TABLE year_end_responses (
  fiscal_year   SMALLINT NOT NULL,
  discord_id    TEXT NOT NULL,
  kind          TEXT CHECK (kind IN ('graduating', 'continuing', 'review')),
  grade_before  SMALLINT,            -- 確認を始めたときの学年
  answer        TEXT CHECK (answer IN ('graduate', 'graduate_school', 'stay', 'leave', 'other')),
  after_leaving TEXT CHECK (after_leaving IN ('obog', 'withdraw')),
  answered_at   TIMESTAMPTZ,
  answer_before_leave      TEXT       -- 締め切り後の退学・転出の届け出で上書きした、元の回答（なければ NULL）
    CHECK (answer_before_leave IN ('graduate', 'graduate_school', 'stay', 'other')),
  answered_at_before_leave TIMESTAMPTZ,  -- 元の回答の answered_at
  applied_at    TIMESTAMPTZ,         -- 一括反映で変更した日時（変更していなければ NULL）
  PRIMARY KEY (fiscal_year, discord_id),
  CONSTRAINT year_end_responses_leaving_check
    CHECK ((after_leaving IS NOT NULL) = (answer IS NOT DISTINCT FROM 'leave')),
  CONSTRAINT year_end_responses_answered_check CHECK ((answer IS NULL) = (answered_at IS NULL)),
  CONSTRAINT year_end_responses_before_leave_check
    CHECK ((answer_before_leave IS NULL) = (answered_at_before_leave IS NULL))
);
```

* 確認を始めると、そのときの `member` 全員の行を作る。未回答の人は `answer` が `NULL`
* 退学・転出の届け出は、確認を始めていない年度にも入るため、`year_end_rounds` への外部キーは付けない。その行は、確認を始めるまで `kind` と `grade_before` が `NULL`

---

## 4. 運用・セキュリティルール

1. **個人情報（PII）の保護**:
   - `student_profiles`（氏名、電話番号、学生番号、メールアドレス）、`join_requests`（氏名、メールアドレス）、`guild_members`・`discord_accounts`（ユーザー名、表示名）、`member_survey_responses`（学生番号）などは個人情報（PII）です。ログ出力やエラーレスポンスに生値を含めないこと。
   - `discord_id` は個人情報として扱いません。個人情報の範囲とログ・エラーの出力規約の詳細は [logging-and-errors.md](./logging-and-errors.md) を参照してください。
2. **権限判定の原則**:
   - アプリケーション側の権限判定は、`user_memberships` から求めた `app_role` で行います（優先順位: admin > member > sub_user > obog > pre_member。`backend/app/db/user_repository.py`）。`v_users_with_app_role` ビューは使いません。JWT の `app_role` クレームは使いません（#269）。
3. **ロール優先度（Position）**:
   - `role_manifests.position` はカテゴリ内の順序です。全体の順序は、`is_locked` のロール → カテゴリの順番 → 未分類の順に導きます（[manifest.md](api/v1/manifest.md#ロールの並び順327)、#327）。`is_locked` は push のときに Discord に合わせて更新します。
4. **マイグレーション運用**:
   - スキーマ変更時は Alembic マイグレーションスクリプトを作成し、ローカル検証後に CI で整合性を確認してください。
5. **Row Level Security（RLS）**:
   - anon キーはブラウザに公開され PostgREST 経由で `public` スキーマにアクセスできるため、`public` の全テーブルで RLS を有効にします（`0006_enable_row_level_security` が `public` の全テーブルを対象に実行）。
   - Backend は所有者ロールで接続するため RLS の影響を受けません（`FORCE ROW LEVEL SECURITY` は付けない）。
   - テーブルを追加するときは、同じマイグレーション内で `ALTER TABLE <table> ENABLE ROW LEVEL SECURITY` を実行してください。ビューを追加するときは `security_invoker = on` を指定してください。

