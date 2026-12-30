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
* **クエリパラメータ**: `fiscal_year`（任意。省くと今の年度）

### レスポンス (200 OK)
```json
{
  "fiscal_year": 2026,
  "years": [2026],
  "can_start": false,
  "round": {
    "closes_on": "2027-03-25",
    "started_at": "2027-03-01T03:00:00+00:00",
    "is_open": true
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
      "membership_types": ["member"]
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
  ]
}
```

* `round`: 確認を始めていない年度は `null`。`is_open` は締め切りの日の終わり（日本時間）まで `true`
* `years`: 選べる年度（確認か届け出がある年度と、今の年度）
* `can_start`: 今、この年度の確認を始められるか
* `kind`・`grade_before`: 確認を始める前の届け出では `null`
* `membership_types`: 今の会員種別
* `untargeted`: 確認を始めた後に会員になり、`members` に入っていない今の会員（会員になった順）。区分も回答もなく、学年は自動では変わらない。確認を始めていない年度と、前の年度より古い年度では空

氏名・学生番号は個人情報のため、ログ・エラーには出しません。

---

## POST `/api/v1/year-end/start`

今の年度の確認を始めます。始めたときの会員（`member`）全員を対象者として保存します。年度に 1 回だけ実行できます。

* **認可レベル**: `Admin`
* **リクエストボディ**: `{"closes_on": "2027-03-25"}`（回答の締め切りの日）

### レスポンス (200 OK)
```json
{ "ok": true, "fiscal_year": 2026, "members": 42 }
```

### エラー (409 Conflict)
`detail` は `{"code": "...", "message": "..."}` です。

| `code` | 意味 |
|---|---|
| `not_in_season` | 2 月・3 月以外 |
| `invalid_closing_date` | 締め切りが、今日から 4 月 30 日までに入っていない |
| `already_started` | この年度の確認はすでに始まっている |
