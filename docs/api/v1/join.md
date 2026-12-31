# 入会申請・仮入会 OTP 認証 API 仕様 (`/api/v1/join`)

本ドキュメントは、入学見込み生等の仮入会申請、ワンタイムパスワード（OTP）送信、および認証コード検証に関する API 仕様です。

---

## POST `/api/v1/join/request`

仮入会申請を受け付け、指定されたメールアドレス宛に 6 桁のワンタイムパスワード（OTP）を送信します。

* **認可レベル**: `Public`（未認証でアクセス可能）
* **制限事項**: `form_type == "prospective-student"` の場合、受付期間（毎年2月1日～4月5日）外は `403 Forbidden` を返します。
* **レート制限**: クライアント IP ごとに 5 回 / 10 分。大学のネットワーク（`133.2.0.0/16`）からは 50 回 / 10 分（[README](../README.md#レート制限)）。
* **リクエストボディ**:
```json
{
  "email": "prospective@example.com",
  "confirm_email": "prospective@example.com",
  "name": "青山 太郎",
  "form_type": "prospective-student",
  "metadata": {
    "year": 2026,
    "department": "理工学部 情報テクノロジー学科",
    "src": "flyer_a",
    "survey": {
      "version": "2027-v1",
      "skipped": false,
      "circle_search_channels": ["対面の新歓・ビラ・体験会", "その他"],
      "circle_search_other": "学内の掲示",
      "digitart_first_channel": "対面の新歓・ビラ・体験会",
      "digitart_first_channel_other": null,
      "join_reasons": ["未経験から始められそう"],
      "join_reasons_other": null,
      "interested_fields": null,
      "interested_fields_other": null
    }
  }
}
```

* `name`: 前後の空白を除いて 1〜100 文字。制御文字や書式文字（Unicode カテゴリ `C*`）は使用不可。メールの本文と宛先表示名には使用しない。
* `metadata`: フォーム固有の項目。`student_id`・`department`・`src` は `join_requests` の同じ名前の列に、ほかは `join_requests.metadata` に保存する（#366）。省略時は `{}`。`student_id` と `department` は、100 文字以内の文字列でなければ、その項目だけを捨てる。
  * `prospective-student`: `year`（入学予定年度、整数）。**必須**。`department`（学部学科）。フォームでは必須だが、Backend では検証しない。
  * `aoyama-student`: `student_id`（学生番号）
  * 両フォーム共通（任意）: `survey`（仮入会のアンケートの回答）、`src`（流入元。QR コードなどの URL の `?s=` の値）。下の「アンケートの回答と流入元」を参照。

#### アンケートの回答と流入元（`metadata.survey` / `metadata.src`）

Backend（`app/services/provisional_survey.py` の `sanitize_join_metadata`）で検証し、**不正な場合はその項目だけを捨てて申請は受け付ける**（エラーにはしない）。捨てたときは理由だけを warning ログに出し、回答の内容は出さない。

* `src`: `^[a-z0-9_]{1,64}$` に一致する文字列。値の決め方（2〜3 桁のコード）と対応表は [src の運用](../../analytics/src.md) を参照。Frontend は URL の `?s=` の値を小文字にし、英数字と `_` 以外を除いてから送る（最初に開いたときの値を `sessionStorage` に保持する）。
* `survey`: 次の 10 項目をすべて持つオブジェクト（過不足があれば捨てる）。

  | 項目 | 型 | 内容 |
  |---|---|---|
  | `version` | string | `"2027-v1"` のみ。選択肢の文言を変えるときは版を上げる |
  | `skipped` | boolean | 「回答せずに進む」を押したとき `true`。このときほかの項目はすべて `null` |
  | `circle_search_channels` | string[] \| null | Q1 サークル探しに使ったもの（複数選択） |
  | `digitart_first_channel` | string \| null | Q2 Digitart を最初に知ったきっかけ（単一選択） |
  | `join_reasons` | string[] \| null | Q3 仮入会の決め手（2 つまで） |
  | `interested_fields` | string[] \| null | Q4 興味のある分野（「まだ決めていない」はほかと同時に選べない） |
  | `circle_search_other` ほか `*_other` | string \| null | 「その他」の記入。その設問で「その他」を選んだときだけ。前後の空白を除いて 1〜200 文字、制御文字・書式文字（Unicode カテゴリ `C*`）は不可。ただし合成絵文字に使うゼロ幅接合子（U+200D）は可 |

  * 答えなかった設問は `null`。配列は空にせず、重複も不可。選択肢は Frontend の `app/join/_components/provisionalSurvey.ts` と同じ文言でなければならない。

### レスポンス (200 OK)
```json
{
  "id": "req-uuid-1234-5678",
  "email": "prospective@example.com",
  "name": "青山 太郎",
  "form_type": "prospective-student",
  "status": "pending",
  "message": "認証コードをメールアドレスに送信しました。"
}
```

* `id` 以外は、リクエストで送られた `email`・`name`・`form_type` と、固定の `status`（`"pending"`）を返す。既存の申請を使い回したとき（[再申請](#同じメールアドレスからの再申請)）も、既存の申請の氏名・申請区分・状態は返さない。この API はログイン不要のため、メールアドレスから登録者の氏名・申請区分・認証の状態を調べられないようにする。

### 同じメールアドレスからの再申請
`join_requests.email` は一意のため、同じメールアドレスからの申請は既存の申請を使い回し、新しい OTP を送る。扱いは既存の申請の `status` で変わる。

| 既存の `status` | 扱い |
|---|---|
| `pending` / `failed`（未認証） | 申請内容をすぐ更新し、`status` を `pending` に戻す |
| `verified`（認証済み） | 申請内容はまだ変えず、`pending_application` 列に `{name, form_type, metadata}` として置く。OTP の認証に成功した時点で反映し、`NULL` に戻す。認証しなければ元の申請内容のまま |
| `completed` | `409 Conflict` |

認証済みの申請は、そのメールアドレスを持つ本人が認証したものなので、認証していない申請で上書きしない。

申請内容（`metadata`）を更新するときは、キーごとに新しい値を優先し、新しい値が空（`null`・空文字・空の配列）なら古い値を残す。`metadata.survey`（仮入会アンケート）は次のように合わせる。

* 新しい申請でアンケートを答えていない（スキップした、または `survey` がない）場合は、古いアンケートを残す。
* 古いアンケートがない・スキップしている・版（`version`）が違う場合は、新しいアンケートをそのまま使う。
* それ以外は設問ごとに、新しい方で答えていない設問だけ古い回答を残す。回答と「その他」の記入はひと組として扱う。

### エラーレスポンス
* `400 Bad Request`: 次のいずれかの場合。`detail` に理由が入る。
  * `email` と `confirm_email` が一致しない（`"Emails do not match"`）。
  * `form_type == "prospective-student"` で `metadata.year` が整数でない、または存在しない（`"metadata.year is required for prospective-student"`）。
* `403 Forbidden`: `form_type == "prospective-student"` で受付期間外の場合。
* `409 Conflict`: 同じメールアドレスの申請が `completed` の場合（`"Email already registered"`）。
* `422 Unprocessable Entity`: リクエストボディの検証に失敗した場合（`name` が上記の制約を満たさない場合を含む）。
* `429 Too Many Requests`: レート制限の上限に達した場合（`"Too many requests. Please try again later."`）。申請の作成・メール送信は行わない。`Retry-After` ヘッダーに待ち秒数が入る。
* `500 Internal Server Error`: OTP メールの送信に失敗した場合（`"Failed to send OTP email"`）、またはその他の処理に失敗した場合（`"Internal server error"`）。

エラーレスポンスの `detail` には固定文言のみを返し、例外メッセージやメール送信 API の応答本文は含めません（詳細は Backend のログに出します。[logging-and-errors.md](../../logging-and-errors.md)）。

---

## POST `/api/v1/join/verify`

メールで受信した 6 桁の OTP コードを検証し、認証が成功した場合はサークルの Discord サーバーへの招待リンクを返却します。

* **認可レベル**: `Public`（未認証でアクセス可能）
* **レート制限**: クライアント IP ごとに 30 回 / 10 分（大学のネットワーク `133.2.0.0/16` からは 300 回 / 10 分）、かつ `join_request_id` ごとに 30 回 / 10 分（[README](../README.md#レート制限)）。
* **リクエストボディ**:
```json
{
  "join_request_id": "req-uuid-1234-5678",
  "otp_code": "123456"
}
```

### レスポンス (200 OK - 認証成功)
```json
{
  "status": "verified",
  "message": "メール認証が完了しました。以下のリンクからDiscordサーバーに参加してください。",
  "discord_invite_url": "https://discord.gg/xxxxxxxxxx",
  "discord_link_token": "<結び付け用のトークン>"
}
```

* `discord_link_token`: 「Discord で参加」（[`POST /api/v1/join/discord`](#post-apiv1joindiscord)）で使う。1 回限り・15 分有効（`JOIN_LINK_TOKEN_EXPIRY_MINUTES`）で、DB にはハッシュだけを保存する。申請 ID はメールアドレスを知っていれば取得できるため、申請 ID では結び付けない。

認証に成功すると、同じトランザクションで `join_requests.status` を `verified` にする（`completed` のときは変えない）。`pending_application` があれば、その申請内容もこのとき反映する（[再申請](#同じメールアドレスからの再申請)）。認証に失敗したときは `join_requests` を変えない。

### エラーレスポンス
* `400 Bad Request`: 次のいずれかの場合。`detail` は `"Invalid or expired OTP code"`。
  * コードが誤っている。試行回数（`attempt_count`）を 1 増やす。
  * コードの有効期限（15分）が切れている。
  * 未検証の OTP が存在しない。
* `409 Conflict`: 同じ OTP の検証が同時に行われており、行ロック（`SELECT ... FOR UPDATE`）の待ち時間が上限（`OTP_LOCK_TIMEOUT_MS` = 3 秒）を超えた場合。試行回数は消費しない。`detail` は `"同じ認証コードの確認が同時に行われています。しばらく待ってから再度お試しください。"`。
* `429 Too Many Requests`: 次のいずれかの場合。
  * 試行回数上限（`attempt_count >= 5`）に達している（`"Maximum OTP attempts exceeded"`）。5 回目の誤入力の時点でコードは失効する。
  * レート制限の上限に達した（`"Too many requests. Please try again later."`）。OTP の照合（試行回数の消費）は行わない。`Retry-After` ヘッダーに待ち秒数が入る。

---

## POST `/api/v1/join/discord`

仮入会の申請に Discord アカウントを結び付け、サーバーに追加します（#347）。Frontend の `/auth/callback` が、Discord の認可の直後に呼びます。

* **認可レベル**: `Authenticated`（Discord 連携済み）。結び付ける Discord ID は、リクエストの値ではなく認証情報から取る。
* **レート制限**: discord_id ごとに 10 回 / 10 分（`JOIN_DISCORD_RATE_LIMIT`）
* **リクエストボディ**:
```json
{
  "link_token": "<POST /api/v1/join/verify の discord_link_token>",
  "provider_token": "<guilds.join を認可した Discord のアクセストークン>"
}
```

どちらの値もログ・DB に残しません。

1. トークンを使用済みにし、`join_requests.discord_id` に記録する
2. Discord の [Add Guild Member](https://docs.discord.com/developers/resources/guild#add-guild-member) でサーバーに追加する（参加済みなら何も変わらない）

pre-member の付与は、参加時に Bot が行います。Bot には「招待を作成」の権限が必要です。

### レスポンス (200 OK)
```json
{ "joined": true }
```

* `joined`: サーバーに追加できたか（参加済みを含む）。`false` でも結び付けは済んでいるため、招待リンクから参加すれば申請と結び付く。

### エラーレスポンス
* `400 Bad Request`: トークンが無効・使用済み・期限切れ（`"Invalid or expired link token"`）。
* `401 Unauthorized`: 未ログイン、または Discord と連携していない。
* `429 Too Many Requests`: レート制限の上限に達した場合。
