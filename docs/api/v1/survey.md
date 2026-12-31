# 入会アンケート API 仕様 (`/api/v1/survey`)

本ドキュメントは、本入会手続き時に回答されるアンケートの保存 API と、仮入会の申請との照合 API の仕様です。

設問は版（`version`）で管理します。現在の版は `2027-v1`（#310）です。設問・選択肢の文言を変えるときは版を上げ、Frontend の `app/join/_components/memberSurvey.ts` と Backend の `app/services/member_survey.py` を同じ内容に直します。2026 年度の版（版なし。設問ごとの列に保存）のリクエストは受け付けません。

---

## POST `/api/v1/survey/match`

本入会の申請者に対応する仮入会の申請（`join_requests`）があるかを判定します。本入会フォームの Step 3 を表示する前に呼び、照合できなかった人にだけ補完の設問（探索手段・最初に知ったきっかけ）を表示します。

* **認可レベル**: `Authenticated`（Discord 連携済み、かつ入会資格（pre_member かつ入会費支払済み）がある本人のみ）。画面で入力された本人確認前の値で照合するため、他人の仮入会の有無を調べられないよう資格のある本人に限る。
* **レート制限**: discord_id ごとに 10 回 / 10 分（`SURVEY_MATCH_RATE_LIMIT`）。
* **リクエストボディ**（本入会フォームの Step 2 の入力値。保存はしない）:
```json
{
  "student_number": "15823001",
  "name": "青山 太郎",
  "department": "理工学部 情報テクノロジー学科"
}
```

### 照合の規則
1. 学生番号から作った大学メールアドレスと `join_requests.email` が一致（大文字・小文字を区別しない。フォームの種類は問わない）→ `email`
2. 1 で見つからず、`form_type = 'prospective-student'` で `metadata.department` が完全一致し、氏名（NFKC で正規化し、空白をすべて除いたもの）が一致する申請が **ちょうど 1 件** → `name_department`。複数あれば誤って紐づけないよう照合しない
3. どちらでもなければ `none`

照合できた申請の `metadata.survey` があり `skipped` が `false` なら、補完の設問は不要（`needs_channel_questions: false`）。申請がない・アンケートがない・スキップした場合は `true`。

### レスポンス (200 OK)
仮入会の回答内容や氏名は返しません。
```json
{
  "matched": true,
  "method": "email",
  "needs_channel_questions": false
}
```

### エラーレスポンス
* `401 Unauthorized`: Discord と連携していない。
* `403 Forbidden`: 入会資格がない。
* `422 Unprocessable Entity`: 入力値の形式が不正（学生番号は本入会フォームと同じ形式、氏名・学部学科は 1〜100 文字）。
* `429 Too Many Requests`: レート制限の上限に達した。
* `500 Internal Server Error`: 照合に失敗した（`"Failed to match provisional request"`）。

照合に使う氏名・メールアドレス・学部学科はログに出しません。

---

## POST `/api/v1/survey/`

本入会フォーム（Step 3）で回答されたアンケートを `member_survey_responses` テーブルへ保存します。照合は Backend でやり直し、その結果（`join_request_id` と `match_method`）を回答と一緒に保存します（画面からは照合結果を受け取らない）。

回答者は、ログインしている Discord アカウントの人（`person_id`）で記録します（#366）。同じ人が同じ版にもう一度答えたときは、新しい回答で上書きします（フォームをやり直すと再送されるため）。どの人にも結び付いていないアカウントと、サブアカウントの回答は、`person_id` を `NULL` にして別の行に保存します。

* **認可レベル**: `Authenticated`（Discord 連携済みユーザー。内部クライアントも可）
* **リクエストヘッダー**: `Authorization: Bearer <SUPABASE_JWT_TOKEN>`
* **リクエストボディ**:
```json
{
  "version": "2027-v1",
  "student_number": "15823001",
  "name": "青山 太郎",
  "department": "理工学部 情報テクノロジー学科",
  "answers": {
    "decision_reasons": ["先輩やメンバーの雰囲気が良かった", "その他"],
    "decision_reasons_other": "友人に誘われた",
    "motivations": ["スキルアップ・学習"],
    "motivations_other": null,
    "engagement_preference": "まだわからない",
    "circle_search_channels": null,
    "circle_search_other": null,
    "digitart_first_channel": null,
    "digitart_first_channel_other": null,
    "feedback": "集合場所が分かりにくかった"
  }
}
```

* `student_number`・`name`・`department`: 照合にだけ使い、回答と一緒には保存しない（`student_number` 列には従来どおり登録済みプロフィールの学生番号を入れる）。
* `answers`: 次の 10 項目をすべて持つオブジェクト。答えなかった設問は `null`。

  | 項目 | 型 | 内容 |
  |---|---|---|
  | `decision_reasons` | string[] \| null | 本入会を決めた理由（2 つまで） |
  | `motivations` | string[] \| null | 活動目的（2026 年度と同じ文言） |
  | `engagement_preference` | string \| null | 今後の関わり方（単一選択。「その他」なし。集計にだけ使う） |
  | `circle_search_channels` | string[] \| null | 補完: サークル探しに使ったもの（仮入会の Q1 と同じキー・選択肢） |
  | `digitart_first_channel` | string \| null | 補完: Digitart を最初に知ったきっかけ（仮入会の Q2 と同じキー・選択肢） |
  | `*_other` | string \| null | 「その他」の記入。その設問で「その他」を選んだときだけ。前後の空白を除いて 1〜200 文字、制御文字・書式文字（Unicode カテゴリ `C*`）は不可。ただし合成絵文字に使うゼロ幅接合子（U+200D）は可 |
  | `feedback` | string \| null | 分かりにくかった点・要望（自由記述）。前後の空白を除いて 1000 文字以内。改行・タブ・ゼロ幅接合子（U+200D）以外の制御文字・書式文字（Unicode カテゴリ `C*`）は不可。空白だけなら `null` |

  * 配列は空にせず、重複も不可。選択肢は上記の定義ファイルと同じ文言でなければならない。

### レスポンス (200 OK)
```json
{
  "id": 42,
  "created_at": "2026-03-28T12:05:00Z"
}
```

### エラーレスポンス
* `401 Unauthorized`: Discord と連携していない。
* `422 Unprocessable Entity`: 版が `2027-v1` でない、入力値の形式が不正、または `answers` の形・値が不正（`"Invalid survey answers"`）。不正の理由だけをログに出し、回答の内容は出さない。
* `500 Internal Server Error`: 保存に失敗した（`"Failed to save survey response"`）。照合に失敗した場合は保存を止めず、`match_method` を `none` として保存する。
