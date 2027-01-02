# API 仕様（FastAPI Backend）

本ドキュメントは、**Digitart サークル認証システム** のバックエンド（FastAPI）が提供する REST API（`/api/v1`）の公式仕様書です。
フロントエンド（Next.js）および Discord Bot は、この API を介して DB アクセスやロール同期を行います。

---

## 1. 認証・認可アーキテクチャ

### 認証ヘッダー
API リクエスト時は、`Authorization` ヘッダーに以下のいずれかを付与します。

1. **ユーザー認証（Frontend -> Backend）**:
   ```http
   Authorization: Bearer <SUPABASE_JWT_TOKEN>
   ```
   - Supabase Auth のセッション JWT を検証します（JWKS 公開鍵または `SUPABASE_JWT_SECRET` による検証）。
   - JWT のクレーム（`sub`、`identities`、`app_metadata`）から安全に `discord_id` を特定します。
   - `v_users_with_app_role` ビューを参照し、有効な `app_role`（`admin`, `member`, `obog`, `pre_member`, `none`）を動的に解決します。JWT の `app_role` クレームは使いません（#269）。

2. **内部・サービス間認証（Discord Bot / 内部バッチ -> Backend）**:
   ```http
   Authorization: Bearer <SHARED_SECRET>
   ```
   - 内部連携用の共有シークレットによる認証です。`app_role: "admin"` 相当の権限として扱われます。

### 認可レベル（アクセス制御）
各エンドポイントには以下の認可レベルが設定されています：

| レベル | 対象ユーザー | 認可失敗時 |
| :--- | :--- | :--- |
| **Public** | 誰でもアクセス可能（未認証可） | - |
| **Authenticated** | ログイン済みユーザー（`get_current_principal`） | `401 Unauthorized` |
| **Member** | `member`, `sub_user`, `obog`, `admin` のいずれか | `403 Forbidden` |
| **Admin** | `admin` ロールのみ（`require_admin`） | `403 Forbidden` |
| **Internal** | `SHARED_SECRET` による内部通信のみ | `401 Unauthorized` / `403 Forbidden` |

### レート制限
外部サービスへの送信（Brevo によるメール送信・Discord チャンネルへの投稿）を起こすエンドポイントには、送信回数の上限があります。上限に達すると送信を行わずに `429 Too Many Requests` を返し、`Retry-After` ヘッダーに次に受け付けられるまでの秒数を入れます。OTP の検証にも、並行リクエストで DB のコネクションプールが枯渇しないように上限があります（#126）。上限値は `backend/app/core/config.py` で定めます。

| エンドポイント | キー | 上限 |
| :--- | :--- | :--- |
| `POST /api/v1/student/otp/send` | `discord_id` | 3 回 / 10 分 |
| `POST /api/v1/join/request` | クライアント IP | 5 回 / 10 分（大学のネットワーク `133.2.0.0/16` からは 50 回 / 10 分） |
| `POST /api/v1/student/otp/verify` | `discord_id` | 18 回 / 10 分 |
| `POST /api/v1/join/verify` | クライアント IP | 30 回 / 10 分（大学のネットワーク `133.2.0.0/16` からは 300 回 / 10 分） |
| `POST /api/v1/join/verify` | `join_request_id` | 30 回 / 10 分 |
| `POST /api/v1/join/discord` | `discord_id` | 10 回 / 10 分 |
| `POST /api/v1/contact/submit` | クライアント IP | 5 回 / 時間 |

- クライアント IP は `X-Forwarded-For` の最右端（ingress が付けた値）を使い、ない場合は接続元のアドレスを使います。Frontend の Server Action から呼ぶ場合は、Frontend が受け取った `X-Forwarded-For` を転送します。
- 大学のネットワークは、学内 Wi-Fi で多くの利用者が同じグローバル IP を共有するため、上限を大幅に緩めています。対象のネットワークは `backend/app/core/config.py` の `RATE_LIMIT_RELAXED_NETWORKS` で定めます。
- OTP 検証の上限は「送信の上限 ×（試行回数の上限 5 回 + 1 回）」です。再送信できる回数だけコードを取り直し、毎回上限まで入力しても超えません。
- 入力チェックで弾かれたリクエストは数えません。送信に失敗したリクエストは数えます。
- カウントは Backend のプロセスのメモリに持つため、再起動でリセットされ、複数プロセス・複数レプリカの間では共有されません（Backend は 1 プロセスで動かす前提です。レプリカを増やす場合は共有ストアへの移行が必要です）。
- 上限超過のログにはエンドポイント名だけを出し、IP アドレスは出しません。

---

## 2. API リソース一覧（詳細仕様へのリンク）

詳細なリクエスト/レスポンススキーマは、各リソースの仕様書を参照してください。

| リソース | ベースパス | 説明 | 詳細仕様書 |
| :--- | :--- | :--- | :--- |
| **ユーザー・認証** | `/api/v1/auth` | ログイン直後の同期、現在のユーザー情報・ロール取得 | [v1/auth.md](./v1/auth.md) |
| **ロール・マニフェスト** | `/api/v1/manifest`, `/api/v1/roles` | ロール定義の取得・一括/差分保存、Discord同期、セルフロール操作 | [v1/manifest.md](./v1/manifest.md) / [v1/roles.md](./v1/roles.md) |
| **会員管理・入会費清算** | `/api/v1/members` | 仮入会者一覧、入会費支払い照合・承認、正式メンバー追加 | [v1/members.md](./v1/members.md) |
| **進級・卒業の確認** | `/api/v1/year-end` | 年度ごとの対象者と回答の一覧、確認の開始 | [v1/year-end.md](./v1/year-end.md) |
| **入会申請・OTP認証** | `/api/v1/join` | 入学見込み生等の仮入会申請、ワンタイムパスワード（OTP）検証 | [v1/join.md](./v1/join.md) |
| **在学生登録・学生認証** | `/api/v1/student` | 本入会適格性チェック、大学メール認証、学生プロフィール管理 | [v1/student.md](./v1/student.md) |
| **入会アンケート** | `/api/v1/survey` | 本入会フォームで入力されたアンケート回答データの保存と、仮入会の申請との照合 | [v1/survey.md](./v1/survey.md) |
| **サブアカウント** | `/api/v1/sub-accounts` | 招待リンクの発行、サブアカウントの登録、紐づくサブアカウントの取得 | [v1/sub-accounts.md](./v1/sub-accounts.md) |
| **お問い合わせ** | `/api/v1/contact` | 問い合わせ受付、Discord チャンネルへの通知 | [v1/contact.md](./v1/contact.md) |
| **開発用ツール** | `/api/v1/dev` | 開発環境での見かけの権限の切替と、本入会の試行（本番環境では自動無効化） | [v1/dev.md](./v1/dev.md) |

---

## 3. 全エンドポイント一覧表

### 3.1. ユーザー・認証 (`/api/v1/auth`)
- `POST /api/v1/auth/login-or-register` (Authenticated): ログイン直後同期・ロール返却 → [詳細](./v1/auth.md#post-apiv1authlogin-or-register)
- `GET /api/v1/auth/me` (Authenticated): ログインユーザー情報取得 → [詳細](./v1/auth.md#get-apiv1authme)
- `GET /api/v1/auth/role-by-sub` (Internal): sub からロール取得 → [詳細](./v1/auth.md#get-apiv1authrole-by-sub)

### 3.2. マニフェスト・ロール (`/api/v1/manifest`, `/api/v1/roles`)
- `GET /api/v1/manifest` (Member): 宣言型ロールマニフェスト取得 → [詳細](./v1/manifest.md#get-apiv1manifest)
- `PUT /api/v1/manifest` (Admin): マニフェスト一括更新 → [詳細](./v1/manifest.md#put-apiv1manifest)
- `PATCH /api/v1/manifest` (Admin): マニフェスト差分更新 → [詳細](./v1/manifest.md#patch-apiv1manifest)
- `POST /api/v1/roles/push` (Admin): DBのロール定義をDiscordへ反映 → [詳細](./v1/roles.md#post-apiv1rolespush)
- `GET /api/v1/roles/push/preview` (Admin): push で失われる、Discord で直接行われたロールの変更を返す → [詳細](./v1/roles.md#get-apiv1rolespushpreview)
- `POST /api/v1/roles/self-batch` (Member): 自身のロール一括付与・解除（バッチ更新） → [詳細](./v1/roles.md#post-apiv1rolesself-batch)
- `GET /api/v1/roles/me/assignments` (Member): 自身のロール割り当て取得 → [詳細](./v1/roles.md#get-apiv1rolesmeassignments)
- `GET /api/v1/roles/lists` (Admin): 管理ロール名・メンバー一覧取得 → [詳細](./v1/roles.md#get-apiv1roleslists)
- `GET /api/v1/roles/members` (Admin): ギルドメンバーとロール割り当て全件取得 → [詳細](./v1/roles.md#get-apiv1rolesmembers)
- `POST /api/v1/roles/members/sync` (Admin): ギルドメンバーと admin の取り込み、会員種別の差分の確認 → [詳細](./v1/roles.md#post-apiv1rolesmemberssync)
- `GET /api/v1/roles/debug/guilds` (Internal): Bot参加ギルド一覧 → [詳細](./v1/roles.md#get-apiv1rolesdebugguilds)

### 3.3. メンバー管理・入会費清算 (`/api/v1/members`)
- `GET /api/v1/members/pre_member/list` (Admin): 仮入会者・入会費支払い状態一覧 → [詳細](./v1/members.md#get-apiv1memberspre_memberlist)
- `POST /api/v1/members/paid_invitation/register` (Admin): 入会費支払い登録・承認 → [詳細](./v1/members.md#post-apiv1memberspaid_invitationregister)
- `POST /api/v1/members/paid_invitation/cancel` (Admin): 入会費の支払い記録の取り消し → [詳細](./v1/members.md#post-apiv1memberspaid_invitationcancel)
- `GET /api/v1/members/paid_invitation/{discord_id}/history` (Admin): 入会費の支払いの履歴 → [詳細](./v1/members.md#get-apiv1memberspaid_invitationdiscord_idhistory)
- `POST /api/v1/members/member/add` (Admin): 正式メンバー登録・ロール付与 → [詳細](./v1/members.md#post-apiv1membersmemberadd)
- `POST /api/v1/members/pre_member/register` (Internal): Botからの仮入会登録 → [詳細](./v1/members.md#post-apiv1memberspre_memberregister)
- `POST /api/v1/members/merge/search` (Admin): 統合するアカウントの検索 → [詳細](./v1/person-merge.md)
- `POST /api/v1/members/merge/preview` (Admin): アカウントを変えた人の統合の確認（何も変更しない） → [詳細](./v1/person-merge.md)
- `POST /api/v1/members/merge` (Admin): アカウントを変えた人の統合 → [詳細](./v1/person-merge.md)
- `POST /api/v1/members/pre_member/cleanup` (Internal): 期限が切れた仮会員を外す → [詳細](./v1/members.md#post-apiv1memberspre_membercleanup)
- `POST /api/v1/members/internal/admin/sync` (Internal): 1人分の admin を Discord の状態に合わせる（Bot からの通知） → [詳細](./v1/members.md#post-apiv1membersinternaladminsync)
- `POST /api/v1/members/internal/admin/reconcile` (Internal): 全員分の admin を Discord と照合する（Bot が起動時と定期的に呼ぶ） → [詳細](./v1/members.md#post-apiv1membersinternaladminreconcile)
- `POST /api/v1/members/internal/role-audit-logs` (Internal): Bot が付け外ししたロールを監査ログに記録 → [詳細](./v1/members.md#post-apiv1membersinternalrole-audit-logs)
- `GET /api/v1/members/internal/lists` (Internal): 内部用メンバーIDリスト照会 → [詳細](./v1/members.md#get-apiv1membersinternallists)
- `GET /api/v1/year-end` (Admin): 進級・卒業の対象者と回答の一覧 → [詳細](./v1/year-end.md#get-apiv1year-end)
- `POST /api/v1/year-end/start` (Admin): 進級・卒業の確認の開始 → [詳細](./v1/year-end.md#post-apiv1year-endstart)
- `GET /api/v1/year-end/me` (Member): 本人の回答と受付の状況 → [詳細](./v1/year-end.md#get-apiv1year-endme)
- `PUT /api/v1/year-end/me` (Member): 留年・休学、退学・転出の届け出 → [詳細](./v1/year-end.md#put-apiv1year-endme)
- `POST /api/v1/year-end/post` (Admin): 未投稿のお知らせ・回答ボタンの投稿 → [詳細](./v1/year-end.md#post-apiv1year-endpost)
- `GET /api/v1/year-end/pending-leaves` (Admin): 対応していない退学・転出の届け出の件数 → [詳細](./v1/year-end.md#get-apiv1year-endpending-leaves)
- `POST /api/v1/year-end/apply` (Admin): 締め切った確認の回答の一括反映 → [詳細](./v1/year-end.md#post-apiv1year-endapply)
- `POST /api/v1/year-end/internal/answer` (Internal): 回答ボタンの回答の保存 → [詳細](./v1/year-end.md#post-apiv1year-endinternalanswer)

### 3.4. 入会申請・仮入会 OTP 認証 (`/api/v1/join`)
- `POST /api/v1/join/request` (Public): 仮入会申請・OTPメール送信 → [詳細](./v1/join.md#post-apiv1joinrequest)
- `POST /api/v1/join/verify` (Public): OTP検証・Discord招待リンク返却 → [詳細](./v1/join.md#post-apiv1joinverify)
- `POST /api/v1/join/discord` (Authenticated): 申請と Discord アカウントの結び付け・サーバーへの追加 → [詳細](./v1/join.md#post-apiv1joindiscord)

### 3.5. 在学生登録・学生認証 (`/api/v1/student`)
- `POST /api/v1/student/validate-eligibility` (Authenticated): 本入会適格性の事前判定 → [詳細](./v1/student.md#post-apiv1studentvalidate-eligibility)
- `POST /api/v1/student/otp/send` (Authenticated): 大学メール宛 OTP 送信 → [詳細](./v1/student.md#post-apiv1studentotpsend)
- `POST /api/v1/student/otp/verify` (Authenticated): 大学メール OTP 検証 → [詳細](./v1/student.md#post-apiv1studentotpverify)
- `GET /api/v1/student/profile` (Authenticated): 学生プロフィール取得 → [詳細](./v1/student.md#get-apiv1studentprofile)
- `POST /api/v1/student/profile` (Authenticated): 学生プロフィール登録・更新 → [詳細](./v1/student.md#post-apiv1studentprofile)

### 3.6. 入会アンケート (`/api/v1/survey`)
- `POST /api/v1/survey/match` (Authenticated・入会資格のある本人): 仮入会の申請との照合（補完の設問の要否） → [詳細](./v1/survey.md#post-apiv1surveymatch)
- `POST /api/v1/survey/` (Authenticated): アンケート回答保存 → [詳細](./v1/survey.md#post-apiv1survey)

### 3.7. サブアカウント (`/api/v1/sub-accounts`)
- `POST /api/v1/sub-accounts/invites` (Member): 招待リンクの発行 → [詳細](./v1/sub-accounts.md#post-apiv1sub-accountsinvites)
- `POST /api/v1/sub-accounts/invites/preview` (Authenticated): 招待の確認画面に出す情報の取得 → [詳細](./v1/sub-accounts.md#post-apiv1sub-accountsinvitespreview)
- `POST /api/v1/sub-accounts/invites/accept` (Authenticated): サブアカウントの登録 → [詳細](./v1/sub-accounts.md#post-apiv1sub-accountsinvitesaccept)
- `GET /api/v1/sub-accounts` (Member): 紐づくサブアカウントの一覧 → [詳細](./v1/sub-accounts.md#get-apiv1sub-accounts)

### 3.8. お問い合わせ (`/api/v1/contact`)
- `POST /api/v1/contact/submit` (Public): 問い合わせ受付・Discordチャンネル通知 → [詳細](./v1/contact.md#post-apiv1contactsubmit)

### 3.9. 開発用ツール (`/api/v1/dev` ※開発環境限定)
- `GET /api/v1/dev/state` (Authenticated): 開発用ロール状態取得 → [詳細](./v1/dev.md#get-apiv1devstate)
- `POST /api/v1/dev/switch-role` (Authenticated): 見かけの権限の切替 → [詳細](./v1/dev.md#post-apiv1devswitch-role)
- `POST` / `DELETE /api/v1/dev/trial` (Authenticated): 記録を保存して本入会を試す・元に戻す → [詳細](./v1/dev.md#post--delete-apiv1devtrial)

### 3.10. システムヘルスチェック
- `GET /health` (Public): 稼働確認 (`{"status": "ok"}`)。DB には接続しない（Liveness 用）。
- `GET /health/db` (Public): DB 疎通確認。プールから接続を借りて `SELECT 1` を実行する（Readiness 確認・死活監視用）。
  - 成功時: `200 OK` / `{"status": "ok", "database": "connected"}`
  - 失敗時（接続・実行エラー、または 5 秒以内に応答がない場合）: `503 Service Unavailable` / `{"status": "error", "database": "disconnected", "detail": "Connection error"}`
  - 失敗の原因（接続先・例外メッセージ）はレスポンスに含めず、Backend のログにだけ出力する。
  - 疎通確認は同時に 1 つだけ実行する。5 秒を超えて 503 を返した後も確認処理は裏で続くため、それが終わるまでの後続リクエストは新たに確認を始めず、実行中の確認の結果を待つ（監視のたびにスレッドとプール接続が積み上がるのを防ぐ）。

---

## 4. 共通エラーハンドリング

API は標準的な HTTP ステータスコードと JSON 形式のエラーレスポンスを返却します。

```json
{
  "detail": "エラーの詳細メッセージ"
}
```

### 主なステータスコード
- `400 Bad Request`: リクエストパラメータ不正、バリデーションエラー
- `401 Unauthorized`: 認証トークン欠落、無効な JWT、期限切れ
- `403 Forbidden`: 権限不足（管理者限定操作、メンバー限定操作へのアクセス拒否）
- `404 Not Found`: 指定リソースが存在しない
- `422 Unprocessable Entity`: Pydantic スキーマ違反
- `500 Internal Server Error`: サーバー内部エラー
- `502 Bad Gateway`: Discord API や Discord Bot との通信失敗
