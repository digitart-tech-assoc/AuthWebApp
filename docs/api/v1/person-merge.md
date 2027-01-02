# アカウントを変えた人の統合 API 仕様 (`/api/v1/members/merge`)

Discord のアカウントを変えた人の情報を、今のアカウントにまとめます（#429）。「前のアカウント」の会員種別・プロフィール・支払いなどを、「今のアカウント」に引き継ぎます。

- 先に `preview` で内容を確認し、返ってきた `plan_token` を付けて実行します。確認した後に内容が変わっていたら、実行しません。
- **統合を元に戻す機能はありません。** 別の人どうしを統合すると、個人情報と権限が混ざります。実行する前に、登録済みの大学メールからの連絡か、対面での学生証で本人を確認してください。
- 実装は `backend/app/db/person_merge_repository.py` です。

---

## POST `/api/v1/members/merge/search`

統合するアカウントを探します。サーバーを抜けた人も見つかります。検索語に氏名や学生番号が入るため、アクセスログに残る URL ではなく、本文で受け取ります。

* **認可レベル**: `Admin`
* **リクエストボディ**: `{ "query": "1A125001" }`（2〜100 文字）
* 学生番号・氏名・Discord のユーザー名と表示名は部分一致、Discord ID は全体の一致で探します。全角と半角、大文字と小文字、空白の有無は区別しません。

### レスポンス (200 OK)
```json
{
  "ok": true,
  "accounts": [
    {
      "discord_id": "123456789012345678",
      "username": "old_user",
      "display_name": "見本",
      "name": "見本 太郎",
      "student_number": "1A125001",
      "account_type": "main",
      "in_server": false,
      "membership_types": ["member"]
    }
  ],
  "truncated": false
}
```

* `in_server`: サーバーにいるか（最後の「Discord から同期」の時点）。統合できるかは、確認のときに Discord で調べ直す
* `truncated`: 10 件を超えたため、一部だけを返したか

---

## POST `/api/v1/members/merge/preview`

統合で行うことと、中止になる理由を返します。何も変更しません。

* **認可レベル**: `Admin`
* **リクエストボディ**:
```json
{ "old_discord_id": "123456789012345678", "new_discord_id": "234567890123456789" }
```

### レスポンス (200 OK)
```json
{
  "ok": true,
  "old": {
    "discord_id": "123456789012345678",
    "username": "old_user",
    "display_name": "見本",
    "name": "見本 太郎",
    "student_number": "1A125001",
    "membership_types": ["member"]
  },
  "new": {
    "discord_id": "234567890123456789",
    "username": "new_user",
    "display_name": "見本",
    "name": "見本 太郎",
    "student_number": null,
    "membership_types": ["pre_member"]
  },
  "membership_type": "member",
  "records": {
    "profile": 1, "payments": 2, "sub_accounts": 0, "join_requests": 2, "survey_responses": 1, "year_end_responses": 1
  },
  "kept_payment": { "recorded_at": "2026-04-10T10:00:00+00:00", "note": "現金" },
  "voided_payment": { "recorded_at": "2026-12-01T10:00:00+00:00", "note": null },
  "blockers": [],
  "plan_token": "3f1c..."
}
```

* `name`: プロフィールの氏名。なければ、結び付いた申請の氏名
* `membership_type`: 統合した後の会員種別。両方にあれば、`member`・`obog`・`pre_member` の順に優先する。どちらにもなければ `null`
* `records`: 統合した後の人に結び付く記録の件数（`payments` は、取り消していない支払い）
* `voided_payment`: 両方に取り消していない支払いがあるときに、取り消し済みにするほう（後に記録したほう）。二重に集金した場合の返金が必要かを、ここで確認する
* `blockers`: 中止になる理由。`{"code", "message"}` の配列で、空なら実行できる

氏名・学生番号・支払いのメモは、ログ・エラーには出しません。

---

## POST `/api/v1/members/merge`

* **認可レベル**: `Admin`
* **リクエストボディ**:
```json
{
  "old_discord_id": "123456789012345678",
  "new_discord_id": "234567890123456789",
  "plan_token": "3f1c...",
  "verified_by": "university_mail"
}
```
  * `verified_by`: 本人をどう確認したか。`university_mail`（登録済みの大学メールからの連絡）または `student_id_card`（対面での学生証）。監査ログに残す
* **レスポンス (200 OK)**: `{"ok": true, "membership_type": "member", "payment_voided": true}`

### 行うこと
共通のアドバイザリーロックと、両方の人の行（`person_id` の順）のロックを取り、1 つのトランザクションで行います。

| 対象 | 扱い |
|---|---|
| `people` | 前のアカウントの人を残す。今のアカウントに別の人の行があれば、記録を移してから消す |
| `discord_accounts` | 前のアカウントを `former` にし、退出済みにする。今のアカウントを本アカウントにする |
| `user_memberships` | 会員種別を今のアカウントに移す。`admin` は移さない（Discord のロールに合わせて、次の照合で決まる） |
| `memberships` | 引き継がないほうを終え（`end_reason` は `merge`）、履歴として残す |
| `payments` | まとめる。両方に取り消していない支払いがあれば、後に記録したほうを取り消し済みにする（画面での取り消しの条件は適用しない） |
| `student_profiles`・`year_end_responses` | 今のアカウントに移す |
| `join_requests`・`member_survey_responses`・`email_verifications` | 残す人にまとめる |
| サブアカウント | 持ち主を今のアカウントに変える。前のアカウントが発行した、使っていない招待は消す |
| ロールの割当 | 今のアカウントに移す。会員種別のロールは、引き継ぐ種別のものだけにする。admin のロールと、Bot が操作できないロールは移さない |

- Discord のロールは変えません。続けて `POST /api/v1/roles/push` を呼んで反映します。
- 変更は `operation = 'person_merge'` で監査ログに残します。`target_type = 'person'` の行に、両方の Discord ID、消えた人の ID、本人の確認の方法、件数が入ります。
- 前のアカウントをもう一度使うときは、前と今を入れ替えて統合します。

### エラー (409)
`detail.code` に理由が入ります。どれも、何も変更しません。

| `code` | 理由 |
|---|---|
| `same_account` | 同じアカウントを指定した（`preview` でも 409 になる） |
| `old_not_found` | 前のアカウントに、引き継ぐ記録がない |
| `old_in_server` / `new_not_in_server` | 前のアカウントがまだサーバーにいる / 今のアカウントがサーバーにいない（実行のたびに Discord で確認する） |
| `sub_account` / `sub_account_limit` | どちらかがサブアカウント / 合わせるとサブアカウントの数が上限を超える |
| `already_merged` / `new_is_former` | すでに統合されている / 今のアカウントが、ほかの人の前のアカウント |
| `both_have_profile` | 両方に学生情報がある |
| `membership_conflict` | 片方が `member`、もう片方が `obog` |
| `role_not_configured` | 引き継ぐ会員種別のロール ID が設定されていない |
| `survey_overlap` / `year_end_overlap` | 同じ版のアンケート / 同じ年度の進級・卒業の回答が、両方にある |
| `plan_changed` | 確認した後に、統合する内容が変わった |

Discord で確認できないときは `502` を返し、何も変更しません。
