# 進級・卒業の確認 API 仕様 (`/api/v1/year-end`)

3 月の進級・卒業の確認（#353）で、年度ごとの対象者と回答を扱う API です。年度は 4 月 1 日 0 時（日本時間）に切り替わり、確認は、終わる年度（2027 年 3 月に行うなら 2026）の番号で保存します。

## 対象者の区分（`kind`）

確認を始めたときの学生番号の課程と学年で決め、後から学年が変わっても変えません（`backend/app/core/year_end.py`）。

| `kind` | 対象 | 扱い |
|---|---|---|
| `graduating` | 学部 4 年・修士 2 年 | 回答を求める |
| `continuing` | 次の学年がある人 | 届け出がなければ学年を 1 つ上げる |
| `review` | 学年か課程が分からない人、プロフィールがない人、博士課程の最終学年（3 年） | 自動では変えず、管理者が確認する |

## 回答（`answer`）

| `answer` | 意味 |
|---|---|
| `graduate` | 卒業して抜ける |
| `graduate_school` | 本学の大学院に進学 |
| `stay` | 留年・休学 |
| `leave` | 退学・転出。`after_leaving` に今後の扱い（`obog`: OB/OG として残る、`withdraw`: 退会する）が入る |
| `other` | その他 |

---

## GET `/api/v1/year-end`

対象者と回答の一覧（未回答を含む）を取得します。

* **認可レベル**: `Admin`
* **クエリパラメータ**: `fiscal_year`（任意。省くと、確認で扱う年度。4 月の間は前の年度、5 月からはその年度）

### レスポンス (200 OK)
```json
{
  "fiscal_year": 2026,
  "years": [2026],
  "can_start": false,
  "round": {
    "closes_on": "2027-03-25",
    "started_at": "2027-03-01T03:00:00+00:00",
    "is_open": true,
    "posted": true
  },
  "members": [
    {
      "discord_id": "123456789012345678",
      "name": "見本 太郎",
      "discord_name": "sample_user",
      "student_number": "1A123001",
      "grade": 4,
      "kind": "graduating",
      "grade_before": 4,
      "answer": "graduate",
      "after_leaving": null,
      "answered_at": "2027-03-05T03:00:00+00:00",
      "membership_types": ["member"],
      "action": "obog",
      "needs_new_student_number": false
    }
  ],
  "untargeted": [
    {
      "discord_id": "123456789012345679",
      "name": "見本 花子",
      "discord_name": "sample_user2",
      "student_number": "1A124002",
      "grade": 3,
      "member_since": "2027-03-12T03:00:00+00:00"
    }
  ],
  "plan_token": "3f1c..."
}
```

* `round`: 確認を始めていない年度は `null`。`is_open` は締め切りの日の終わり（日本時間）まで `true`。`posted` は、お知らせと回答ボタンの両方を Discord に投稿したか
* `years`: 選べる年度（確認か届け出がある年度と、確認で扱う年度）
* `can_start`: 今、この年度の確認を始められるか
* `kind`・`grade_before`: 確認を始める前の届け出では `null`
* `membership_types`: 今の会員種別
* `action`: 一括反映で行うこと（[POST `/apply`](#post-apiv1year-endapply)）。反映していない人のうち、会員でなくなった人は `null`
* `needs_new_student_number`: 「本学の大学院に進学」と回答した会員が、まだ新しい学生番号を登録していないか。区分が卒業の対象のままで、学年も確認を始めたときから変わっていなければ `true`
* `plan_token`: 反映する内容（変更する人・変更の種類・今の学年）を表す値。反映するときに送る
* `untargeted`: 確認を始めた後に会員になり、`members` に入っていない今の会員（会員になった順）。区分も回答もなく、学年は自動では変わらない。確認を始めていない年度と、前の年度より古い年度では空

氏名・学生番号は個人情報のため、ログ・エラーには出しません。

---

## POST `/api/v1/year-end/start`

今の年度の確認を始めます。始めたときの会員（`member`）全員を対象者として保存し、Discord の `DISCORD_ANNOUNCEMENT_CHANNEL_ID` のチャンネルに次の 2 通を投稿します。年度に 1 回だけ実行できます。

1. 全体へのお知らせ（`MEMBER_ROLE_IDS` のロールへのメンション）
2. 回答ボタン（学部 4 年・修士 2 年の学年ロールへのメンション。「学年」カテゴリの「B4」「M2」。「院生」など、ほかの学年にも付くロールは除く）

投稿に失敗しても、始めたことは取り消しません（`posted` が `false`。[POST `/post`](#post-apiv1year-endpost) で投稿し直します）。

* **認可レベル**: `Admin`
* **リクエストボディ**: `{"closes_on": "2027-03-25"}`（回答の締め切りの日）

### レスポンス (200 OK)
```json
{ "ok": true, "fiscal_year": 2026, "members": 42, "posted": true }
```

### エラー (409 Conflict)
`detail` は `{"code": "...", "message": "..."}` です。

| `code` | 意味 |
|---|---|
| `not_in_season` | 2 月・3 月以外 |
| `invalid_closing_date` | 締め切りが、今日から 4 月 30 日までに入っていない |
| `already_started` | この年度の確認はすでに始まっている |
| `discord_not_configured` | `DISCORD_ANNOUNCEMENT_CHANNEL_ID`・`DISCORD_TOKEN`・`MEMBER_ROLE_IDS` が足りないか、「学年」カテゴリに「B4」「M2」のロールがない（同じ名前のロールが複数ある場合と、まだ Discord に反映していない場合を含む） |

---

## POST `/api/v1/year-end/post`

始めた確認のうち、まだ投稿していないメッセージだけを Discord に投稿します。投稿済みのメッセージは送りません。

* **認可レベル**: `Admin`
* **リクエストボディ**: なし
* **レスポンス (200 OK)**: `{"ok": true}`
* **エラー**: 409（`not_started`・`already_posting`・`closed`・`discord_not_configured`）、502（Discord への投稿の失敗）

二重に投稿しない仕組み:
- 1 通ごとにメッセージの ID を `year_end_rounds` に保存し、保存済みのものは送らない
- 投稿中は `posting_at` に印を付け、同時に実行された 2 つ目を `already_posting` にする（処理が落ちて残った印は 5 分で無効）
- Discord の `nonce` と `enforce_nonce` を付け、応答を受け取れなかった直後の送り直しでも新しく投稿されないようにする

---

## GET `/api/v1/year-end/me`

本人の回答と、受付の状況を取得します。年度（`fiscal_year`）は、受付期間中ならその年度です。期間の外では、退学・転出を届け出ていればその年度（前の年度を含む。複数あれば新しいほう）、なければ今日の年度です。

* **認可レベル**: `Member`（会員・OB/OG・サブアカウント・admin）

### レスポンス (200 OK)
```json
{
  "fiscal_year": 2026,
  "is_member": true,
  "closes_on": "2027-03-25",
  "is_open": true,
  "answer": "leave",
  "after_leaving": "obog"
}
```

* `is_member`: `member` の行があるか。`false` の人（OB/OG・サブアカウント）は届け出を出せない
* `closes_on`: 確認を始めていなければ `null`

---

## PUT `/api/v1/year-end/me`

本人の届け出を保存します。退学・転出（`leave`）の届け出と、その取り消しは、受付期間の外でもいつでもできます。保存する年度は [GET `/me`](#get-apiv1year-endme) と同じで、年度が変わった後も、前の年度の届け出を変更・取り消しできます。受付期間中は何度でも変更でき、回答ボタン（`/internal/answer`）の回答も上書きします（後に出したものが有効）。卒業の対象者も、留年などの場合はこの API で届け出られます。

* **認可レベル**: `Member`（`member` の行がある人だけ保存できる）
* **リクエストボディ**: `{"answer": "leave", "after_leaving": "obog"}`
  * `answer`: `stay`・`leave`、または `null`（回答を取り消して未回答に戻す。締め切りまでに出した回答を、締め切り後の `leave` で上書きしていた場合は、元の回答に戻す）
  * `after_leaving`: `answer` が `leave` のときだけ必須（`obog`・`withdraw`）
* **レスポンス (200 OK)**: `{"ok": true}`
* **エラー (409)**: `not_member`、`closed`（受付期間の外で、`leave` とその取り消し以外）

退学・転出を新しく届け出たとき（今後の扱いを変えたときを含む）は、`DISCORD_SYSTEM_ADMIN_CHANNEL_ID` のチャンネルに知らせます。だれが届け出たかは書きません。通知に失敗しても、届け出は保存します。

確認を始めた後に会員になった人の届け出は、`kind` が `null` の行として保存します。

---

## GET `/api/v1/year-end/pending-leaves`

退学・転出を届け出て、まだ会員（`member`）のままの人の数を、年度ごとに取得します。

* **認可レベル**: `Admin`
* **レスポンス (200 OK)**: `{"years": [{"fiscal_year": 2026, "count": 2}]}`（いなければ空の配列）

---

## POST `/api/v1/year-end/apply`

締め切った確認の回答を、1 つのトランザクションで DB に反映します。

* **認可レベル**: `Admin`
* **リクエストボディ**: `{"fiscal_year": 2026, "plan_token": "3f1c..."}`（一覧で受け取った `plan_token`）
* **レスポンス (200 OK)**: `{"ok": true, "obog": 12, "grade_up": 30}`（変更した人数）

| `action` | 対象 | 行うこと |
|---|---|---|
| `obog` | 「卒業して抜ける」と回答した人 | 会員ロールの割当を `OBOG_ROLE_IDS` に変え、会員種別を OB/OG にする。仮会員の行か割当が残っていれば外す。学年のロールは外し、学部学科のロールは残す |
| `grade_up` | 区分が `continuing` で、届け出がない人 | 学年を 1 つ上げ、学年のロールの割当を変える |
| `keep` | 「本学の大学院に進学」「留年・休学」の人。確認を始めた後に、本人が学年を変えた人 | 変えない |
| `manual` | 卒業の対象者の未回答、「その他」「退学・転出」、区分が `review` の人など | 変えない（管理者が確認する） |
| `applied` | 反映済みの人 | 変えない |

- 変更した人には `year_end_responses.applied_at` を付けるため、同じ年度に 2 回実行しても、学年が 2 つ上がることはありません。
- Bot が操作できない学年のロールは、付け外しの対象から除きます。上の学年のロールが操作できないときは、今の学年のロールも外しません（学年は上げます）。判定と、特定できないときの扱いは、プロフィールの保存と同じです（[student.md](student.md)、#418）。
- Discord のロールは変えません。画面は、続けて `POST /api/v1/roles/push` を呼んで反映します。
- 変更は監査ログに `operation = 'year_end_apply'` で記録します。

### エラー (409)
`not_started`、`still_open`（締め切りの前）、`plan_changed`（一覧を取得した後に、回答・学年・会員種別が変わった）、`obog_role_not_configured`（OB/OG にする人がいるのに `OBOG_ROLE_IDS` が未設定）、`membership_assignment_invalid`（OB/OG にする人に sub垢 のロールも付いているなど、会員種別が 1 つにならない。`detail.discord_id` に原因の人の Discord ID が入る）。どれも、何も変更しません。

---

## POST `/api/v1/year-end/internal/answer`

回答ボタンで選んだ回答を保存します。締め切りまでは上書きできます。

* **認可レベル**: `Internal`（`SHARED_SECRET`。Bot だけが呼ぶ）
* **リクエストボディ**: `{"fiscal_year": 2026, "discord_id": "123456789012345678", "answer": "graduate"}`（`answer` は `graduate`・`graduate_school`・`other`）
* **レスポンス (200 OK)**: `{"ok": true}`
* **エラー (409)**: `closed`（始まっていない、または締め切りの後）、`not_target`（`kind` が `graduating` の会員ではない）
