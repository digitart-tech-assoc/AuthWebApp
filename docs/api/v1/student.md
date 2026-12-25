# 在学生登録・学生認証 API 仕様 (`/api/v1/student`)

本ドキュメントは、在学生の本入会フローにおける適格性チェック、大学メールアドレス（`@aoyama.jp`）宛のワンタイムパスワード（OTP）送信・検証、および学生プロフィールの取得・保存に関する API 仕様です。

---

## POST `/api/v1/student/validate-eligibility`

ログイン中のユーザーが本入会手続きを行える状態かどうか（Discord連携済みか、仮入会ロールを所持しているか、部費支払い済みか）を判定します。

* **認可レベル**: `Authenticated`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**: なし

### レスポンス (200 OK)
```json
{
  "is_discord_linked": true,
  "is_pre_member": true,
  "is_paid": true,
  "can_register": true,
  "reason": "本入会手続きが可能です。"
}
```

* `can_register`: `false` の場合、フロントエンドで理由に応じたガイダンス（「まずはDiscordサーバーに参加してください」「入会費の支払い確認をお待ちください」等）を表示します。

---

## POST `/api/v1/student/otp/send`

学生番号を入力した際、大学メールアドレス（例: `c5624xxx@aoyama.jp`）を自動生成し、そのアドレス宛に 6 桁の確認コード（OTP）を送信します。

* **認可レベル**: `Authenticated`
* **レート制限**: `discord_id` ごとに 3 回 / 10 分（[README](../README.md#レート制限)）。同じネットワークの利用者どうしが上限を共有しないよう、IP 単位では制限しない。
* **リクエストボディ**:
```json
{
  "student_number": "1A241234",
  "name": "青山 太郎"
}
```

### レスポンス (200 OK)
```json
{
  "email_aoyama": "c5624123@aoyama.jp",
  "message": "大学メールアドレス宛に認証コードを送信しました。",
  "expires_in_seconds": 600
}
```

### エラーレスポンス (403 Forbidden)
入会資格（仮入会ロール所持かつ入会費支払い済み）を満たさない場合、処理を行わずに返却します。
```json
{ "detail": "入会予定者リストに登録されていません" }
```
* `detail` は `"入会予定者リストに登録されていません"` または `"入会費の支払いが確認できません"`。

### エラーレスポンス (429 Too Many Requests)
レート制限の上限に達した場合（`"Too many requests. Please try again later."`）。OTP の発行・メール送信は行わない。`Retry-After` ヘッダーに待ち秒数が入る。入会資格の確認（403）はレート制限より先に行う。

---

## POST `/api/v1/student/otp/verify`

大学メール宛に届いた 6 桁の OTP コードを検証し、メール所有権の確認を完了します。
ロールの割当（`role_member_assignments`）と会員種別（`user_memberships`）は変更しません。本会員化（`POST /api/v1/student/profile`）までは `pre_member` のままです（#251）。

* **認可レベル**: `Authenticated`
* **レート制限**: `discord_id` ごとに 18 回 / 10 分（[README](../README.md#レート制限)）。
* **リクエストボディ**:
```json
{
  "code": "582914"
}
```

### レスポンス (200 OK)
```json
{
  "verified": true,
  "message": "メール認証が完了しました。"
}
```

### エラーレスポンス (400 Bad Request)
次のいずれかの場合。`detail` に理由が入ります。
* コードが誤っている（`"Incorrect OTP code."`）。試行回数（`attempt_count`）を 1 増やす。
* コードの有効期限（10分）が切れている、または OTP が存在しない（`"OTP not found or expired. Please request a new one."`）。

### エラーレスポンス (401 Unauthorized)
Discord アカウントが連携されていない場合（`"Discord account not linked"`）。

### エラーレスポンス (403 Forbidden)
入会資格（仮入会ロール所持かつ入会費支払い済み）を満たさない場合、OTP の照合（試行回数の消費）を行わずに返却します。
```json
{ "detail": "入会予定者リストに登録されていません" }
```
* `detail` は `"入会予定者リストに登録されていません"` または `"入会費の支払いが確認できません"`。

### エラーレスポンス (409 Conflict)
同じ OTP の検証が同時に行われており、行ロック（`SELECT ... FOR UPDATE`）の待ち時間が上限（`OTP_LOCK_TIMEOUT_MS` = 3 秒）を超えた場合。試行回数は消費しない。`detail` は `"同じ認証コードの確認が同時に行われています。しばらく待ってから再度お試しください。"`。

### エラーレスポンス (429 Too Many Requests)
次のいずれかの場合。
* 試行回数上限（`attempt_count >= 5`）に達している（`"Too many attempts. Please request a new OTP."`）。5 回目の誤入力の時点でコードは失効する。
* レート制限の上限に達した（`"Too many requests. Please try again later."`）。入会資格の確認と OTP の照合（試行回数の消費）は行わない。`Retry-After` ヘッダーに待ち秒数が入る。

---

## GET `/api/v1/student/profile`

ログイン中のユーザーに紐づく登録済み学生プロフィールを取得します。

* **認可レベル**: `Authenticated`
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`

### レスポンス (200 OK)
```json
{
  "id": "prof-uuid-1234",
  "discord_id": "123456789012345678",
  "student_number": "1A241234",
  "name": "青山 太郎",
  "furigana": "アオヤマ タロウ",
  "department": "理工学部情報テクノロジー学科",
  "gender": "男性",
  "phone": "090-1234-5678",
  "email_aoyama": "c5624123@aoyama.jp",
  "grade": 3,
  "email_verified": true,
  "otp_verified": true,
  "profile_submitted_at": "2026-03-28T12:00:00Z"
}
```

---

## POST `/api/v1/student/profile`

本入会フォームで入力された学生プロフィールを確定保存し、本入会登録を完了します。
※前提として、入会資格（仮入会ロール所持かつ入会費支払い済み）を満たし、事前の OTP 検証が完了している必要があります。
※OTP は、最新のものが認証済みで、その宛先が `student_number` から作った大学メールアドレスと一致する必要があります（#360）。学生番号の文字列ではなくメールアドレスどうしを比べるため、表記が違っても同じ宛先になる学生番号は一致とみなします。確認は本会員化と同じトランザクションで行います。
※既に `member` / `obog` / `admin` のユーザーはプロフィール更新として扱い、入会資格・OTP の検証を省略します。
※サブアカウント（`user_memberships` に `sub_user` の行がある人）は、本アカウントと学生情報が重複するため、登録も更新もできません（#341）。`app_role` は `admin` / `member` が優先されるため、行で判定します。

新規入会のときは、本会員化（`user_memberships` の `pre_member` の行を消し、同じ `assigned_by` で `member` の行を作る）と同じトランザクションで、ロールの割当を次のように変更します（#251）。
* `MEMBER_ROLE_IDS` のロールの割当を追加し、`PRE_MEMBER_ROLE_ID` のロールの割当を外す。
* 変更は監査ログ（`role_audit_logs`、`target_type = 'member_roles'`）に記録する。
* コミット後、Discord で `MEMBER_ROLE_IDS` のロールを付与する（pre-member ロールはここでは外さない。次の push で、割当に合わせて外れる）。

登録済みの会員（プロフィール更新）では、`pre_member` の行が残っていても、会員種別・ロールの割当・Discord のロールを変更しません（obog に member ロールを付けないため）。

`email_verified` と `email_verified_at` は、次のように保存します（#360）。
* 新規入会: OTP の宛先を確認したうえで、`TRUE` と現在時刻にする。
* 登録済みの会員の更新で、メールアドレスが変わらない: どちらも変えない。
* 登録済みの会員の更新で、メールアドレスが変わる（プロフィールを初めて保存する場合を含む）: OTP で確認していないため、`FALSE` と `NULL` にする。保存はできる（新しい大学メールの認証を必須にする対応は #359）。

学部学科のロールは、次のように反映します（#351）。
* 新規入会、初めての保存、学部学科の変更のときだけ、`DEPARTMENT_ROLE_IDS`（[backend.md](../../backend.md)）に合わせてロールを付け外しする。それ以外の保存では、管理者が変えたロールを戻さないよう、何も変えない。
* 対応にない学部学科（手入力など）では、ロールを付けない。前の学部学科のロールは外す。対応に書かれていないロールには触れない。
* 割当（`role_member_assignments`）はプロフィールと同じトランザクションで保存する。Discord への反映に失敗しても保存は成功とし、次の push で反映する。

`grade`（学年）は、次のように保存します（#350）。
* `grade` を送ったとき: その値を保存する（`null` は空欄にする）。`/profile` では、本人が学年を選び直したときだけ送る。
* `grade` を省略したとき: 新規入会、初めての保存、学生番号の変更（大文字・小文字の違いを除く）では、学生番号から計算する。それ以外では今の学年を変えない。
* 計算方法: 今の年度（4 月始まり・日本時間） − 入学年度（学生番号の 4〜5 文字目） + 1。計算できない番号（古い形式、`2`・`S` で始まる番号など）と、下の範囲を外れる場合は `null` にする。

| 学生番号の先頭 | 課程 | 学年の範囲 |
|---|---|---|
| `1` | 学部 | 1〜4 |
| `3` | 修士・博士前期 | 1〜2 |
| `4` | 博士・博士後期 | 1〜3 |
| それ以外 | 不明 | 1〜4（本人が選ぶ場合だけ。自動では計算しない） |

* **認可レベル**: `Authenticated`
* **リクエストボディ**（`grade` は省略可）:
```json
{
  "student_number": "1A241234",
  "name": "青山 太郎",
  "furigana": "アオヤマ タロウ",
  "department": "理工学部情報テクノロジー学科",
  "gender": "男性",
  "phone": "090-1234-5678",
  "grade": 3
}
```

### レスポンス (200 OK)
保存された学生プロフィール情報が返却されます。`grade` は保存後の学年です（未設定なら `null`）。

### エラーレスポンス
* `403 Forbidden`: 入会資格を満たさない（`detail` は上記 OTP 送信 API と同じ）。入会資格は本会員化と同一トランザクション内でも行ロック付きで再検証するため、事前確認後に支払情報の失効・削除や仮入会ロールの削除があった場合も 403 となり、プロフィール保存・会員ロール付与は行われない。
  * 本会員化のトランザクションでは、`member` / `sub_user` の行、または sub垢 ロール（`SUB_USER_ROLE_IDS`）の割当がないことも確認する。ある場合は `"すでに会員として登録されているため、入会登録はできません"` の 403 となり、何も変更しない（新規入会かどうかを認証時の `app_role` で判断しているため、JWT の claim が古い場合などに member と sub垢 の両方を持つ状態にしないため。#264）。
  * 確認の前に、会員種別を変える全経路で共通のアドバイザリーロックを取る（[db.md](../../db.md) の `user_memberships`）。
* `403 Forbidden`: サブアカウントである（`"サブアカウントは学生プロフィールを登録できません"`）。プロフィールは保存しない。
* `400 Bad Request`: OTP 検証が完了していない（`"OTP verification required"`）、または認証した OTP の宛先と学生番号が一致しない（`"認証したメールアドレスと学生番号が一致しません"`）。何も変更しない。学生番号を変えたときは、OTP を送信し直して認証する。
* `422 Unprocessable Entity`: 入力の形式が正しくない、または `grade` が課程の学年の範囲を外れる。
