# Backend 要件定義・アーキテクチャ (FastAPI)

## 1. 概要
FastAPI (Python 3.11+) を採用した、本システムのコアビジネスロジックおよびデータベースアクセス層を集約するバックエンドサーバーです。
フロントエンド（Next.js）および Discord Bot は、すべてこのバックエンドが提供する REST API（`/api/v1`）を介して安全にデータ操作・同期を行います。

> [!TIP]
> **API 仕様書・DB スキーマ**:
> - API エンドポイント詳細仕様: [docs/api/README.md](./api/README.md)
> - データベーススキーマ仕様: [docs/db.md](./db.md)

---

## 2. 主要責務

1. **データベース操作の集中管理**:
   - PostgreSQL (Supabase) への全クエリ・トランザクション処理を一元管理。
   - Alembic によるマイグレーション管理。
   - DB アクセスは同期処理（psycopg）のため、`async def` のエンドポイントから呼ぶときは `await asyncio.to_thread(func, *args)` で別スレッドに逃がし、イベントループを止めない。bcrypt によるハッシュ化・照合も同様に扱う。
2. **認証・動的 RBAC 認可**:
   - Supabase Auth の JWT（RS256 / ES256 / HS256）を署名検証。
   - `v_users_with_app_role` ビューによるロール（`admin`, `member`, `obog`, `pre_member`, `none`）の動的判定。
   - 権限の正は DB。JWT に `app_role` クレーム（ルート・`app_metadata`）が入っていても使わない（DB で外した権限が JWT の更新まで残るのを防ぐ。#269）。DB から取得できない場合は `none` として扱う。
   - 内部連携用 `SHARED_SECRET` によるベアラートークン認証。
3. **入会・認証ロジック**:
   - ワンタイムパスワード（OTP）の生成、bcrypt ハッシュ化、試行回数制限（最大5回）、有効期限管理。
   - 青山学院大学の学生メールアドレス自動導出および在学生所有権の検証。
   - Brevo（メール配信 API）による OTP 送信。開発環境では Brevo を使わず、ローカルの受信ツールに送る（下の「開発環境のメール」）。
4. **Discord Bot・外部サービス連携**:
   - Discord Bot 受信用エンドポイント（`POST /internal/sync`）への同期要求発行。
   - Discord API 直接呼び出し（ギルドメンバー情報・ロール一覧の取得、チャンネルへの Embed 通知）。
   - 期限が切れた仮会員を外す処理（`pre_member_removal_log`）。Bot が 1 日 1 回呼ぶ。
5. **開発環境用サポート**:
   - ローカル検証用ロール切替 API。見かけの権限だけを切り替える。本入会を試すときだけ、記録を保存して DB と Discord を変え、終わったら戻す（`FASTAPI_ENV` ホワイトリスト判定により、本番環境では自動遮断）。

---

## 3. 必要な環境変数（Backend）

環境変数は [`.env.example`](../.env.example) に準拠します：

| 環境変数 | 必須 | 説明 |
| :--- | :---: | :--- |
| `DATABASE_URL` | ○ | PostgreSQL 接続文字列（Supabase Pooler / Transaction mode） |
| `DB_POOL_SIZE` | - | クライアント側コネクションプールで常時保持する接続数（デフォルト: `5`） |
| `DB_POOL_MAX_OVERFLOW` | - | `DB_POOL_SIZE` を超えて一時的に作成できる接続数（デフォルト: `5`） |
| `DB_POOL_TIMEOUT` | - | プール枯渇時に接続の返却を待つ秒数。超過するとエラー（デフォルト: `10`） |
| `DB_POOL_RECYCLE` | - | 接続を再作成するまでの経過秒数。Pooler 側のアイドル切断対策（デフォルト: `300`） |
| `SHARED_SECRET` | ○ | 内部サービス間通信用シークレット。16文字以上。`FASTAPI_ENV=production` で未設定または16文字未満の場合は起動しない（それ以外の環境では警告のみ） |
| `SUPABASE_JWT_SECRET` | ○ | Supabase JWT 署名検証シークレット（HS256用） |
| `NEXT_PUBLIC_SUPABASE_URL` | ○ | Supabase プロジェクト URL（JWKS 公開鍵取得用） |
| `DISCORD_TOKEN` | ○ | Discord Bot トークン（メンバー取得・ロール操作用） |
| `DISCORD_GUILD_ID` | ○ | 対象 Discord サーバー（ギルド）の ID |
| `ADMIN_ROLE_IDS` | ○ | admin ロールの Discord ロール ID（カンマ区切りで複数指定可）。会員種別はロール名ではなく ID で判定する |
| `MEMBER_ROLE_IDS` | ○ | member ロールの Discord ロール ID（カンマ区切りで複数指定可） |
| `PRE_MEMBER_ROLE_ID` | ○ | pre-member ロールの Discord ロール ID |
| `OBOG_ROLE_IDS` | - | OBOG ロールの Discord ロール ID（カンマ区切りで複数指定可）。未設定の場合、`/members/sync` で obog の差分を計算せず、退会した人のサブアカウントも自動で外さない（[manifest.md](./api/v1/manifest.md)） |
| `SUB_USER_ROLE_IDS` | - | sub垢 ロールの Discord ロール ID（カンマ区切りで複数指定可）。未設定の場合、`/members/sync` で sub_user の差分を計算せず、退会した人のサブアカウントも自動で外さない（[manifest.md](./api/v1/manifest.md)）。サブアカウントの招待の発行・確認・登録も断る（[sub-accounts.md](./api/v1/sub-accounts.md)。#419） |
| `MEMBERSHIP_SOURCE` | - | 会員種別とロールの割当の読み取り元。`legacy`（既定。今のテーブル）または `memberships`（新しいテーブル）。ほかの値では起動しない（「会員種別の読み取り元の切り替え」を参照。#369） |
| `BOT_INTERNAL_URL` | - | Discord Bot サーバーの内部 URL（`http://host:8000` でも、`/internal/sync` までを含む URL でもよい。デフォルト: `http://discord-bot:8000`）。旧名の `DISCORD_BOT_URL` は、`BOT_INTERNAL_URL` が未設定のときだけ読む |
| `BREVO_API_KEY` | ○ | Brevo メール送信 API キー。`MAIL_BACKEND=smtp` のときは不要 |
| `BREVO_SENDER_EMAIL` | ○ | 送信元メールアドレス |
| `BREVO_SENDER_NAME` | ○ | 送信元表示名 |
| `MAIL_BACKEND` | - | メールの送信先。`brevo`（デフォルト）または `smtp`。`smtp` は開発環境（`FASTAPI_ENV` が `development` / `dev` / `local`）でだけ使え、それ以外では起動しない |
| `SMTP_HOST` / `SMTP_PORT` | - | `MAIL_BACKEND=smtp` のときの接続先（デフォルト: `localhost` / `1025`）。認証と暗号化には対応しない |
| `DISCORD_ANNOUNCEMENT_CHANNEL_ID` | - | 全体へのお知らせを投稿する Discord チャンネル ID。進級・卒業の確認のお知らせと回答ボタンに使う。お知らせに載せる届け出ページの URL には、`FRONTEND_ORIGIN` の先頭の値を使う。未設定の場合は確認を始められない（[api/v1/year-end.md](./api/v1/year-end.md)） |
| `DISCORD_SYSTEM_MEMBER_CHANNEL_ID` | - | member が見られる、システムのメッセージを投稿する Discord チャンネル ID。新規ロールの作成を知らせる。未設定の場合は通知しない（[api/v1/roles.md](./api/v1/roles.md#新規ロールの作成の通知)） |
| `DISCORD_SYSTEM_ADMIN_CHANNEL_ID` | ○ | admin だけが見られる、システムのメッセージを投稿する Discord チャンネル ID。お問い合わせ（個人情報を含む）と、退学・転出の届け出を知らせる。未設定の場合、お問い合わせの送信は 500 になり、届け出は警告ログだけを残す |
| `FASTAPI_ENV` | - | 稼働環境（`production`, `development`, `local` 等）。`production` では `ADMIN_ROLE_IDS` / `MEMBER_ROLE_IDS` / `PRE_MEMBER_ROLE_ID` が未設定だと起動しない（それ以外の環境では警告のみ） |

---

## 4. 開発・検証コマンド
- サーバー起動: `uvicorn app.main:app --host 0.0.0.0 --port 5174 --reload`
- テスト実行: `pytest`
- DB マイグレーション適用: `alembic upgrade head`（手順は下の「DB マイグレーション」）
  - **本番では、Backend をデプロイする前に適用してください。** 未適用のものがあると、デプロイスクリプトが中止します（下の「デプロイ時の確認」）。例えば `0007_add_role_audit_logs` を適用せずに新しい Backend を動かすと、`role_audit_logs` への記録が失敗するため、マニフェストの保存やロールの割り当ての更新がすべて失敗します。
- マイグレーション作成: `alembic revision -m "<message>"`
- 動作確認: `docker compose up --build` で Docker 環境を立ち上げて実施

### 開発環境のメール
`docker compose up` の環境では、認証コード（OTP）と招待リンクのメールを、Brevo ではなく [Mailpit](https://mailpit.axllent.org/) に送ります。メールは外部に届きません。

- 届いたメールは <http://localhost:8025> で確認します。`mailpit` コンテナを作り直すと消えます。
- Brevo から実際に送るときは、`.env` に `MAIL_BACKEND=brevo` を設定します。実在の人に届くため、宛先に注意してください。

### DB マイグレーション
スキーマの正本は Alembic（`backend/alembic/versions/`）だけです。Backend は起動時にテーブルを作りません（#361 で `init_db()` と `SKIP_DB_INIT` を廃止）。

- **新しい環境・空の DB:** `alembic upgrade head` だけで、必要なテーブル・ビュー・RLS がそろいます。Docker で実行する場合は、イメージをビルドしてから `docker compose run --rm backend alembic upgrade head` を実行します。`DATABASE_URL` の接続先に適用されるため、実行前に接続先を確認してください。
- **以前 `init_db()` だけで作った開発用 DB:** `alembic_version` がないため、`0001_initial` が `relation "role_categories" already exists` で失敗します。空の DB を作り直して適用してください。
- **本番（2026-12-24 時点）:** `0009` まで適用済みです。以降は `upgrade head` だけを実行します。**`stamp` は実行しないでください**（適用済みの記録が巻き戻ります）。
- **`alembic_version` が実際の構造より古い DB（2026-12-24 時点の開発環境）:** `alembic current` が `0003_add_student_registration` なのに `0004`〜`0007` のテーブルがあると、`upgrade head` は `0004` で `already exists` になり失敗します。`pre_member_removal_log`・`member_survey_responses`・`role_audit_logs` があり、`public` の全テーブルで RLS が有効なことを確かめてから、一度だけ次の順に実行します（`0008` は、認証済みなのに `pending` のままの申請を `verified` に直します）。
  ```bash
  alembic stamp 0007_add_role_audit_logs   # 適用済みの記録だけを直す（テーブルは変えない）
  alembic upgrade head
  ```
- **デプロイ時の確認:** `deploy.sh` / `deploy--no-cache.sh` は、イメージをビルドしたあと、本番を変える前に `check-migrations.sh` を実行します。新しいイメージの中のマイグレーションと `.env` の `DATABASE_URL` の DB を比べ、次の場合はデプロイを中止します。自動では適用しません。
  - **未適用のものがある:** バックアップを取り、内容を確認してから、表示されるコマンドで適用して、もう一度デプロイします。動いている Pod の中の `alembic` は古いイメージのもので、新しいマイグレーションを含まないため、使わないでください。
    ```bash
    docker run --rm --env-file .env authwebapp-backend:<バージョン> alembic upgrade head
    ```
  - **DB のほうが新しい:** コードが最新か確認します。古いバージョンに切り戻すときは、そのバージョンが今の DB で動くことを確かめてから、`ALLOW_NEWER_DB=true ./deploy.sh <バージョン>` を実行します。
  - **確認できない（DB に接続できないなど）:** 接続文字列などが出るのを防ぐため、エラーの内容は表示しません。表示されるコマンドで原因を確認します。
- **適用済みのマイグレーションは書き換えず、** 変更は新しいリビジョンで追加します。テーブルや列を変えたら、[db.md](db.md) と `tests/test_schema_from_alembic.py` の `EXPECTED_COLUMNS` も更新します。
- **`0010_consolidate_schema` の downgrade は何もしません。** 元からあったテーブルとデータを消さないためです。`downgrade base` のあとも `users` などは残り、そのまま `upgrade head` を再適用できます。
- **検証:** 実際の PostgreSQL で構築結果を確かめるテストは、`MIGRATION_TEST_DATABASE_URL` を設定したときだけ実行されます（CI の `DB Migration Check` では常に実行）。同じサーバーに一時的な DB を作って消すため、ローカルの使い捨ての PostgreSQL を指定してください。

```bash
docker run -d --rm --name migration-test -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:55432:5432 postgres:15-alpine
MIGRATION_TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/postgres pytest tests/test_schema_from_alembic.py tests/test_people.py tests/test_purge_withdrawn.py tests/test_person_links.py tests/test_request_columns.py tests/test_memberships.py tests/test_email_verifications.py tests/test_person_merge.py tests/test_role_assignments.py tests/test_membership_source.py tests/test_dev_trial.py tests/test_dev_api.py
docker stop migration-test
```

### 依存パッケージの更新
使う版は、間接的に入るものも含めて `requirements.txt`（本番）と `test-requirements.txt`（テスト用）に固定しています。CI と本番用のイメージは、どちらも同じ `requirements.txt` を使います。この 2 つは生成されるファイルのため、直接編集しません。

- **ふだんの更新:** Dependabot が週に 1 回、更新の PR を作ります。CI の結果を確認してマージします。
- **パッケージの追加・範囲の変更:** `requirements.in`（テスト用は `test-requirements.in`）を編集し、`backend/` で次を実行します。本番と同じ Python 3.11（Linux）で生成するため、Docker を使います。すでに固定されている版は、変える必要がなければそのまま残ります。
  ```bash
  docker run --rm -v "$PWD:/w" -w /w python:3.11-slim sh -c "pip install -q pip-tools && pip-compile -q --strip-extras requirements.in && pip-compile -q --strip-extras test-requirements.in"
  ```
  Discord Bot も同じ方法で固定しています。`discord-bot/requirements.in` を編集し、`discord-bot/` で上のコマンドの `requirements.in` までを実行します（テスト用のファイルはありません）。
- **テスト用のファイル名:** `requirements.in` より名前の順で後にします。Dependabot は `-c requirements.txt` の参照を見ずに名前の順で作り直すため、先になると更新に失敗するか、2 つのファイルの版がずれるおそれがあります（[dependabot-core の Issue 16499](https://github.com/dependabot/dependabot-core/issues/16499)）。
- **手元へのインストール:** `pip install -r requirements.txt -r test-requirements.txt`
- Windows だけで必要なパッケージ（`colorama` など）は固定の対象外で、インストールした時点の版が入ります。

## 5. 保守用スクリプト

### 人・アカウント・支払い・ロールの割当の補正（`app.scripts.sync_people`、#364・#365・#366・#368・#369）

`people` と `discord_accounts`（[db.md](db.md)）を今のテーブルに合わせ、`paid_invitations` の支払いのうち `payments` にないものを取り込み、プロフィール・申請・アンケートの `person_id` と、申請の列（`student_id` など）を埋め、会員種別の履歴（`memberships`）を今の会員種別に、ロールの割当（`role_assignments`）を `role_member_assignments` に合わせます。マイグレーション（`0020_people`・`0021_payments`・`0022_person_links`・`0023_request_columns`・`0024_memberships`・`0026_role_assignments`）の適用からデプロイまでの間は、古いコードが新しいテーブルに書かないため、その間の変更をデプロイの後に反映します。

```bash
python -m app.scripts.sync_people           # 件数の確認だけ（dry-run。何も書き込まない）
python -m app.scripts.sync_people --apply   # 反映する
```

1. マイグレーションを適用し、間を空けずにデプロイする。
2. すぐに `--apply` で反映する。それまで、適用からデプロイまでの間に記録した支払いは「未払い」に、取り消した支払いは「支払済み」に見える。
3. `0020_people` を適用したときは、管理画面の「Discord から同期」を実行し、参加日時を Discord の値に直す。
4. 引数なしで実行し、件数がすべて 0 になることを確認する。

- `0022_person_links` の適用からデプロイまでの間に、本入会の手続き中の人が保存したアンケートは、誰の回答か分からないため `person_id` を埋められません。手続き中の人がいない時間に、間を空けずにデプロイしてください。
- `0024_memberships` を適用してからデプロイするまでの間は、仮会員をサブアカウントに登録する操作（招待リンク・ロール管理の保存）が失敗します。古いコードが、`memberships` に行のある人を消そうとするためです。データは壊れず、デプロイの後にやり直せます。適用したまま Backend を前の版に戻したときも、同じ操作が失敗し続けます。間を空けずにデプロイしてください。
- `0026_role_assignments` は、行のない状態でテーブルを作ります。どのロールが会員種別のものかは環境変数で決まり、マイグレーションからは分からないためです。**会員種別のロール ID の環境変数がある、Backend のコンテナ内で実行してください。** ないと、何もせずに終わります（会員種別のロールまで写さないようにするため）。
- 出力は件数だけです。何度実行しても、人・アカウント・支払いは重複しません。新しいコードで取り消した支払いも、復活しません。
- 適用からデプロイまでの間に退会・失効した人の `people.withdrawn_at` は、補正できません（今のテーブルに、失った会員種別が残らないため）。
- `payments` に切り替えた後は `paid_invitations` に書きません。切り替える前のバージョンに戻すと、その後の記録と取り消しは反映されていないように見えます。マイグレーションを取り消す（downgrade）と、その分の記録は失われます。

### 新旧の権限の比較（`app.scripts.compare_app_roles`、#368）
今の権限（`user_memberships`）と、新しい権限（`memberships` から求めるビュー `account_app_roles`）を、全アカウントで比べます。何も書き込みません。

```bash
python -m app.scripts.compare_app_roles
```

- `differences` は、差がある人の Discord ID を「今の権限 -> 新しい権限」ごとに並べたものです。空なら終了コード 0、差があれば 1 で終わります。
- `expected_expired_pre_members` は、期限が過ぎていて、1 日 1 回の処理でまだ外れていない仮会員です。その処理が動くまでの意図した差で、終了コードには含めません。1 日たっても残っていれば、Bot のログで処理が失敗していないかを確認します。
- 差があれば、先に `python -m app.scripts.sync_people` で食い違いの件数を確認します。

**権限の判定を切り替える（#369）条件:** 下の「会員種別の読み取り元の切り替え」を参照。

### 新旧のロールの割当の比較（`app.scripts.compare_role_assignments`、#369）
push で Discord に送る割当を、今のテーブル（`role_member_assignments`）と、新しい求め方（`role_assignments` と、会員種別・admin から計算したロール）で、全員分比べます。何も書き込みません。会員種別のロール ID の環境変数が必要です。

```bash
python -m app.scripts.compare_role_assignments
```

- `differences` は、ロール ID ごとの差です。`added` は切り替えるとロールが付く人、`removed` は外れる人です。空なら終了コード 0、差があれば 1 で終わります。
- `expected_expired_pre_members` は、期限が過ぎていて、1 日 1 回の処理でまだ外れていない仮会員です。意図した差で、終了コードには含めません。
- 差があれば、先に `python -m app.scripts.sync_people` で食い違いの件数を確認します。会員の記録がないのに member などのロールだけが割り当てられている人は、`/roles` で外すか、正しい種別を付けます。

読み取りを切り替える（#369）前に、上の権限の比較と合わせて、差がないことを確認します。

### 会員種別の読み取り元の切り替え（`MEMBERSHIP_SOURCE`、#369）

権限の判定・Discord への反映・画面の表示に使う会員種別と割当を、今のテーブルと新しいテーブルのどちらから読むかを、環境変数で切り替えます。**書き込みは、どちらの設定でも両方に行うため、いつでも切り替えて、いつでも戻せます。**

| `MEMBERSHIP_SOURCE` | 読む表 |
|---|---|
| `legacy`（既定） | `user_memberships`、`role_member_assignments` |
| `memberships` | `memberships`、`discord_accounts`、`role_assignments` |

**切り替える時期と条件**
- 開発環境で、切り替えと切り戻しを確認している（2027-01-02 に確認済み）
- 本番で、週 1 回の確認で 2 回続けて、`compare_app_roles` と `compare_role_assignments` の差が 0 件
- 2027 年 1 月 18 日までに切り替える。2 月 1 日に入学予定者の受付が始まるため、2 週間は様子を見る。間に合わなければ、年度の切り替えが終わる 5 月以降にする

**切り替える手順**
1. `main` をデプロイする（`MEMBERSHIP_SOURCE` を読まない古い版では、設定しても切り替わらない）。
2. Backend のコンテナ内で `sync_people`・`compare_app_roles`・`compare_role_assignments` を実行し、食い違いと差が 0 件であることを確認する。
3. サーバーの `.env` に `MEMBERSHIP_SOURCE=memberships` を書き、`deploy.sh` を実行する（Secret は `.env` から作り直される）。次のコマンドで、`memberships` と表示されることを確認する。
   ```bash
   microk8s kubectl exec deployment/authwebapp-backend-deployment -- printenv MEMBERSHIP_SOURCE
   ```
4. 管理者・会員・サブアカウント・仮会員のそれぞれでログインし、画面を開けることを確認する。
5. `/roles` で「Discord から同期」を実行し、会員種別の差分と、push で失われる変更が増えていないことを確認する。

**切り替えた後:** 3 月の年度末の一括反映が終わるまで、手順 2 の 2 つの比較を週 1 回続けます。差が出たら `legacy` に戻し、原因を調べます。旧テーブルの削除（#370）は 5 月以降に行い、それまではいつでも戻せるようにします。

**戻す手順:** サーバーの `.env` の `MEMBERSHIP_SOURCE` を `legacy` にし（または消し）、`deploy.sh` を実行する。データの移し替えは要りません。

**切り替えると変わること**
- 仮会員は、期限が切れるとすぐに権限がなくなります（`legacy` では、1 日 1 回の処理のとき）。
- サーバーを抜けた管理者は、退出が記録された時点で管理者でなくなります。
- サブアカウントの権限は、持ち主の会員種別で決まります。
- ロール管理のメンバーリストで、サブアカウントと管理者の付けた日時は空になります（API の `assigned_by` も空）。

会員種別を変える処理の途中の確認（同時に持てない種別など）は、どちらの設定でも今のテーブルで行います。今のテーブルを変えた後、新しいテーブルに写す前に読むものがあるためです。#370 で、書き込みも新しいテーブルに一本化します。

### 退会した人の情報の削除（`app.scripts.purge_withdrawn`、#428）

退会した人と、仮会員の期限が切れた人の情報を、[プライバシーポリシー](pages/privacy/index.md)の期限に合わせて消します。自動では動かないため、**退会・失効から 14 日たった後、30 日になる前に、サーバーを操作できる担当者が実行してください。**

> **消した情報は元に戻せません。** Supabase の Free プランの公式ページには、日次バックアップの記載がありません。必ず先に引数なしで件数を確認してください。

```bash
python -m app.scripts.purge_withdrawn                                  # 件数の確認だけ（dry-run。何も消さない）
python -m app.scripts.purge_withdrawn --apply --summary-saved          # 消す
python -m app.scripts.purge_withdrawn --discord-id <Discord ID>        # 本人から削除の申し出があった人の件数の確認
python -m app.scripts.purge_withdrawn --discord-id <Discord ID> --apply --summary-saved   # その人を消す
```

1. 管理画面の「Discord から同期」を実行する（サーバーを抜けたことを反映するため）。
2. 引数なしで実行し、件数を確認する。
3. `rows` に `join_requests` があれば、[匿名の集計](analytics/retention.md)を保存する。`--summary-saved` は、保存したことを示すためのもので、付けないと申請を消せない。付けずに `--apply` を実行したときは、先に件数を確認し、確認に失敗した人がいれば、だれの情報も消さずに終わる。
4. `--apply` を付けて実行する。
5. `still_in_server` に Discord ID が出たら、その人をサーバーから外し、手順 1 からやり直す。

| 時期 | 消すもの |
| :--- | :--- |
| 退会・失効から 14 日後 | プロフィール、仮入会の申請、アンケート、メールの確認の記録、3 月の確認の回答、サブアカウントの招待、開発用に保存した記録（`dev_trial_snapshots`）、支払いのメモと取り消しの理由、ログイン用のアカウント（`users` と Supabase の `auth.users`）、Discord の名前とロールの割当 |
| サーバーを抜けて 14 日後（どの人にも結び付いていないアカウント） | 上と同じものと、Discord ID。退会で本アカウントとの対応が消えたサブアカウントが当たる |
| 退会・失効した年度の 4 年後の年度末の後 | Discord ID。支払いの記録（`payments`）は、誰のものか分からない形で残る |
| 本人から削除の申し出があったとき（`--discord-id`） | 上のすべて。期限を待たない |

**消さない人・情報**

- 会員種別（admin を含む）が残っている人。`has_membership` に Discord ID を表示します。
- サーバーにいる人の名前・割当・Discord ID。次の同期で戻るため、登録情報だけを消します。
- 退会した後に出し直した申請。
- 人（`person_id`）とも、確認済みのメールとも結び付かない申請と、本人を特定できないアンケート（人・学生番号・プロフィールのどれとも結び付かないもの）。
- 監査ログ（`role_audit_logs`）。保存期間が別（1 年）のため残します。支払いのメモと取り消しの理由の写しも、ここには残ります。

**出力の読み方**

- 出力は件数と Discord ID だけです。`waiting` は、退会・失効から 14 日たっていない人数です。その間に会員種別を戻せば、対象から外れます。
- 1 人ずつ確定します。`errors` があるときは終了コードが 1 になり、失敗した人の情報は元のまま残ります。もう一度実行してください。
- `sync_people` との食い違いがあると、何もせずに終わります。先に `sync_people --apply` を実行してください。
- ログインしたままの人は、アカウントを消しても、発行済みのトークンの期限が切れるまでアクセスできます。その間に `users` の行が作り直されることがありますが、次に実行したときに消えます。

### 学年の一括設定（`app.scripts.set_student_grades`、#350）

学年（`student_profiles.grade`）が空欄の人に、学生番号から計算した学年を設定します。学年の列を追加したあとに、Backend のコンテナ内で 1 回だけ実行します（本人が後から空欄にした行も対象になるため）。学年が入っている行は変えません。

```bash
python -m app.scripts.set_student_grades           # 件数の確認だけ（dry-run。何も書き込まない）
python -m app.scripts.set_student_grades --apply   # 反映する
```

出力は件数だけです。`not_calculable` は、学生番号から計算できず空欄のまま残る人数です。

### 学部学科・学年のロールの一括反映（`app.scripts.sync_profile_roles`、#351・#352）

member / obog の人（sub垢 を除く）のロールの割当（`role_member_assignments`）を、学生プロフィールの学部学科と学年に合わせます。対応表（`backend/app/core/profile_roles.py` の `DEPARTMENT_ROLE_NAMES` と `GRADE_ROLE_NAMES`）にあるロールだけを変えます。学年が空欄の人の学年ロールは変えず、OB/OG（obog の行があり member の行がない人）の学年ロールは外します。手作業で付けたロールとの差分は、dry-run で確認できます。

対応表には、学部学科名や学年と、管理画面のロール名を書きます。ロール ID は「学部学科」「学年」カテゴリのロールから名前で引くため、環境ごとの設定は要りません。

```bash
python -m app.scripts.sync_profile_roles             # 件数の確認だけ（dry-run）
python -m app.scripts.sync_profile_roles --details   # 人ごとの差分（Discord ID とロール ID）も表示する
python -m app.scripts.sync_profile_roles --apply     # 反映する（監査ログに operation = 'profile_role_backfill' で記録する）
```

**学部学科・学年のロールは、Discord で Bot の最上位ロールより下に置いてください。** Bot が操作できないロール（Bot の最上位ロール以上のロールと managed ロール）は、割当を変えても push で反映されないため、一括反映でもプロフィールの保存でも付け外しの対象から除きます（#418）。

一括反映は、この判定のために Discord に問い合わせます（`DISCORD_TOKEN` と `DISCORD_GUILD_ID` を使います）。Bot が操作できるロールを特定できないときは、何も変えずに終了コード 1 で終わります。

1. 管理画面の「Discord同期」を実行し、手作業で付けたロールを DB に取り込む。
2. `--details` で差分を確認する。
3. `--apply` で反映する。変わるのは DB だけなので、管理画面から push して Discord にも反映する。

出力の `unresolved_role_names` は、「学部学科」「学年」カテゴリにないか、同じ名前のロールが複数あるロール名です。これらのロールは変えません。これらを付けるはずの人では、同じ種類（学部学科または学年）のほかのロールも変えません。管理画面のロール名か対応表を直してから、もう一度実行してください。

`unmanageable_roles` は、Bot が操作できないため除いたロール（ロール名とロール ID）です。扱いは `unresolved_role_names` と同じで、これらを付けるはずの人では、同じ種類のほかのロールも変えません。Discord でロールを Bot の最上位ロールより下に移してから、もう一度実行してください。

`skipped_members` は、この 2 つの理由で学部学科のロールを変えなかった人数です（学年の人数は含みません）。

学部のロールを学科ごとに分けるときは、次の順に行います。

1. 管理画面の「学部学科」カテゴリに学科のロールを作り、push して Discord にも作成する（push の前に対応表をデプロイすると、次の push まで Discord のロールは変わらない）。
2. 対応表に「学部 学科」の行を足してデプロイする。学科の行が優先されるため、一部の学科だけを先に分けることもできる。「学部」の行はまだ消さない。
3. 上の手順で一括反映する。
4. 「学部」の行が不要になったら、対応表から消す（一括反映の前に消すと、古い学部のロールが外れずに残る）。

### 会員種別とロールの割当の整理（`app.scripts.fix_membership_assignments`、#251）
`user_memberships`（会員種別）と `role_member_assignments`（ロールの割当）の既存データの食い違いを整理します。内容は `app/db/membership_backfill.py` を参照してください。

- sub垢 と member の両方を持つ人: member ロールの割当を外します。sub_user の行もある場合は member の行も消します。
- 行はあるが割当がない人（member / sub_user / obog / pre_member）: その種別のロールの割当を補完します。ただし次の場合は補完せず、件数だけを表示します。
  - 補完すると、同時に持てない組（member・sub垢・OB/OG・pre-member のうち 2 つ）になる場合（`skipped_conflicting_rows`）。例: OTP 検証済みでプロフィール未送信の、pre_member の行と member の割当を持つ人
  - sub垢 の割当があり、sub_user の行がなく member の行だけがある人（`member_rows_of_sub_role_holders`）。先に sync で揃えてください
- 割当はあるが行がない人: 変更せず、件数だけを表示します（`assignments_without_row`）。
- admin の行と admin ロールの割当は扱いません。
- 任意の種別（`SUB_USER_ROLE_IDS` / `OBOG_ROLE_IDS`）が未設定だと、その種別は整理しません。出力の `unconfigured_role_id_env_vars` で確認してください。

```bash
# Backend のコンテナ内で実行する（DATABASE_URL と会員種別のロール ID の環境変数が必要）
python -m app.scripts.fix_membership_assignments           # 件数の確認だけ（dry-run。何も書き込まない）
python -m app.scripts.fix_membership_assignments --apply   # 反映する（監査ログに operation = 'membership_backfill' で記録する）
```

- 出力は件数だけで、Discord ID は出しません。`--apply` では、記録した監査ログの `request_id` も出します。
- 両テーブルのロックを 5 秒待っても取れない場合は、何も変更せずに失敗します。時間をおいて再実行してください。

#### 推奨する手順
> **#251 段階 6 以降の注意:** sync は member / sub_user / obog / pre_member の行を書き込まなくなりました。下の手順 2・6 と、`member_rows_of_sub_role_holders` の「先に sync で揃えてください」は、段階 6 より前の手順です。段階 6 以降に件数が 0 でない場合は、管理画面の割当の保存で揃えてください。

**#173 の修正（push 後の Bot の reconcile が届くようになる）より前に行ってください。** 行はあるが割当がない人は、reconcile が届くと push のたびにロールを外して付け直すことになります。

1. sub垢 ロールの Discord の権限を確認する（手順 5 の push で、sub垢 と member の両方を持つ人の member ロールが外れるため）。
2. 管理画面の「Discord同期」（`POST /api/v1/roles/members/sync`）を実行し、sub垢 を持つ人の行を sub_user に揃える。
3. dry-run で件数を確認する。`skipped_conflicting_rows` / `member_rows_of_sub_role_holders` / `assignments_without_row` が 0 でない場合は、個別に確認する。
4. `--apply` で反映する。
5. 管理画面から push する（補完した割当が Discord に付き、外した member ロールが外れる）。429 で途中で止まった場合は、もう一度 push する。
6. 必要なら、もう一度 sync する。
