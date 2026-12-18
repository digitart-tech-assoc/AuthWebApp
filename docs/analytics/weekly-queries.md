# 週次集計の SQL

新歓期間（特に 4 月）に週 1 回、DB で手動実行して、所属別の仮入会数や経路別の本入会率を確認するための SQL です。アプリには集計の機能がないため、ここにある SQL をそのまま使い、週ごとに定義が変わらないようにします。

読み方の注意は [分析の注意点](./README.md#分析の注意点) を先に読んでください。

## 実行のしかた

1. 読み取りだけの権限で DB に接続する（Supabase の SQL エディタなど）。
2. 下の **「共通部分」** をコピーし、続けて実行したいクエリ（**「1.」〜「6.」** のどれか 1 つ）を貼り付けて、まとめて実行する。共通部分は `WITH` で始まり、各クエリは `SELECT` で始まります。
3. 年度が変わったら、共通部分の `since`（集計の開始日）を書き換える。

- どのクエリも、出力は件数と割合だけで、個人を特定できる列（氏名・メールアドレス・学生番号・申請の id など）は出しません。クエリを書き換えるときも、この方針を守ってください。
- 件数が少ない区分（目安: 3 件未満）は、運営の外に出す資料では「3 件未満」とまとめて書いてください。所属と経路の組み合わせで個人が分かることがあります。
- 書き込みをする SQL（`INSERT` / `UPDATE` / `DELETE`）は使いません。

---

## 共通部分

仮入会の申請 1 件を 1 行にし、所属 3 区分・状態・アンケートの回答状況・`src` の内容を付けます。

```sql
WITH params AS (
  -- 集計の開始日（日本時間）。年度が変わったら書き換える
  SELECT TIMESTAMPTZ '2027-01-01 00:00:00+09' AS since
),
-- 学部名（入学予定者の metadata.department の最初の語）→ 所属 3 区分
faculty_group(faculty, affiliation) AS (
  VALUES
    ('統計データサイエンス学環', '学環'),
    ('文学部', '青山文系'), ('経済学部', '青山文系'), ('法学部', '青山文系'), ('経営学部', '青山文系'),
    ('国際政治経済学部', '青山文系'), ('総合文化政策学部', '青山文系'), ('教育人間科学部', '青山文系'),
    ('理工学部', '相模原'), ('社会情報学部', '相模原'), ('地球社会共生学部', '相模原'), ('コミュニティ人間科学部', '相模原')
),
-- 学生番号の先頭 3 文字（学科コード。frontend/src/lib/validation.ts の DEPARTMENTS_FOR_CODE）→ 所属 3 区分
-- 統計データサイエンス学環の学科コードは未確認。確認したら ('???', '学環') を追加する
code_group(code, affiliation) AS (
  VALUES
    ('113', '青山文系'), ('114', '青山文系'), ('115', '青山文系'), ('116', '青山文系'), ('118', '青山文系'),
    ('121', '青山文系'), ('122', '青山文系'), ('131', '青山文系'), ('132', '青山文系'),
    ('141', '青山文系'), ('142', '青山文系'), ('161', '青山文系'), ('162', '青山文系'), ('164', '青山文系'),
    ('171', '青山文系'), ('191', '青山文系'), ('192', '青山文系'),
    ('152', '相模原'), ('154', '相模原'), ('156', '相模原'), ('157', '相模原'), ('158', '相模原'),
    ('159', '相模原'), ('15A', '相模原'), ('181', '相模原'), ('1A1', '相模原'), ('1B1', '相模原')
),
-- src のキャンパス・媒体の数字の意味（docs/analytics/src.md）
src_campus(digit, campus) AS (
  VALUES ('0', '全体'), ('1', '青山'), ('2', '相模原')
),
src_media(digit, media) AS (
  VALUES ('1', '特設ページ'), ('2', 'ホームページ'), ('3', 'ビラ'), ('4', '対面ブース'),
         ('5', 'X'), ('6', 'Instagram'), ('7', 'DM'), ('f', 'その他')
),
base AS (
  SELECT
    jr.id,
    jr.email,
    jr.form_type,
    jr.created_at AT TIME ZONE 'Asia/Tokyo' AS created_jst,
    -- metadata は環境によって json 型・jsonb 型のどちらもあるため、jsonb にそろえる
    jr.metadata::jsonb -> 'survey' AS survey,
    jr.metadata::jsonb ->> 'src' AS src,
    split_part(jr.metadata::jsonb ->> 'department', ' ', 1) AS faculty,
    left(regexp_replace(upper(coalesce(jr.metadata::jsonb ->> 'student_id', '')), '^A', ''), 3) AS student_code,
    -- 形式（docs/analytics/src.md）に合う src だけをコードとして扱う。2 桁は全体、3 桁はキャンパス指定。
    -- 媒体の位置（最後から 2 文字目）だけ英字（a〜f）を許す
    CASE WHEN jr.metadata::jsonb ->> 'src' ~ '^[1-9]?[1-9a-f][1-9]$' THEN jr.metadata::jsonb ->> 'src' END AS src_code
  FROM join_requests jr, params
  WHERE jr.form_type IN ('aoyama-student', 'prospective-student')
    AND jr.created_at >= params.since
),
provisional AS (
  SELECT
    b.created_jst,
    date_trunc('week', b.created_jst)::date AS week_start,  -- 月曜始まり
    b.form_type,
    CASE
      WHEN b.form_type = 'prospective-student' THEN coalesce(fg.affiliation, 'その他・不明')
      ELSE coalesce(cg.affiliation, 'その他・不明')
    END AS affiliation,
    -- 状態: 本入会 > 認証済み > 申請のみ（#306 が直るまで join_requests.status は使わない）
    CASE
      WHEN EXISTS (SELECT 1 FROM member_survey_responses m WHERE m.join_request_id = b.id)
        OR EXISTS (
          SELECT 1 FROM student_profiles sp
          WHERE lower(sp.email_aoyama) = lower(b.email) AND sp.profile_submitted_at IS NOT NULL
        )
        THEN '本入会'
      WHEN EXISTS (SELECT 1 FROM otp_codes oc WHERE oc.join_request_id = b.id AND oc.verified_at IS NOT NULL)
        THEN '認証済み'
      ELSE '申請のみ'
    END AS status,
    b.survey,
    CASE
      WHEN b.survey IS NULL THEN 'アンケートなし'
      WHEN (b.survey ->> 'skipped')::boolean THEN '全体を飛ばした'
      WHEN (
        (jsonb_typeof(b.survey -> 'circle_search_channels') = 'array')::int
        + (jsonb_typeof(b.survey -> 'digitart_first_channel') = 'string')::int
        + (jsonb_typeof(b.survey -> 'join_reasons') = 'array')::int
        + (jsonb_typeof(b.survey -> 'interested_fields') = 'array')::int
      ) = 4 THEN 'すべて回答'
      WHEN (
        (jsonb_typeof(b.survey -> 'circle_search_channels') = 'array')::int
        + (jsonb_typeof(b.survey -> 'digitart_first_channel') = 'string')::int
        + (jsonb_typeof(b.survey -> 'join_reasons') = 'array')::int
        + (jsonb_typeof(b.survey -> 'interested_fields') = 'array')::int
      ) = 0 THEN '何も選ばずに送信'
      ELSE '一部だけ回答'
    END AS survey_state,
    b.src_code,
    CASE
      WHEN b.src IS NULL THEN 'なし'
      ELSE coalesce(sc.campus, '不明')
    END AS src_campus,
    CASE
      WHEN b.src IS NULL THEN 'なし'
      ELSE coalesce(sm.media, '不明')
    END AS src_media
  FROM base b
  LEFT JOIN faculty_group fg ON fg.faculty = b.faculty
  LEFT JOIN code_group cg ON cg.code = b.student_code
  -- 2 桁（全体）は頭に 0 を補って 3 桁にそろえ、1 桁目をキャンパス、2 桁目を媒体として読む
  LEFT JOIN src_campus sc ON sc.digit = substr(lpad(b.src_code, 3, '0'), 1, 1)
  LEFT JOIN src_media sm ON sm.digit = substr(lpad(b.src_code, 3, '0'), 2, 1)
)
```

- **所属 3 区分**: 学環／青山文系／相模原。入学予定者は申請時に選んだ学部学科、在学生は学生番号の学科コードで決めます。大学院生・候補にない学部学科を手入力した人・学科コードが表にない人は「その他・不明」です。
- **状態**: 本入会のアンケートで照合された（[#310](../api/v1/survey.md)）、または大学メールが一致する学生プロフィールが提出済みなら「本入会」。そうでなく、メール認証に成功していれば「認証済み」。どちらでもなければ「申請のみ」。
- **週**: 申請日（日本時間）を含む週の月曜日。

---

## 1. 所属 3 区分 × 週 × 状態の件数

```sql
SELECT
  week_start AS 週の月曜,
  affiliation AS 所属,
  count(*) AS 申請,
  count(*) FILTER (WHERE status IN ('認証済み', '本入会')) AS 認証済み以上,
  count(*) FILTER (WHERE status = '本入会') AS 本入会
FROM provisional
GROUP BY week_start, affiliation
ORDER BY week_start, affiliation;
```

## 2. 「最初に知ったきっかけ」（Q2）別の仮入会数と本入会率

```sql
SELECT
  CASE
    WHEN survey IS NULL OR (survey ->> 'skipped')::boolean THEN '（アンケートなし・飛ばした）'
    ELSE coalesce(survey ->> 'digitart_first_channel', '（未回答）')
  END AS 最初に知ったきっかけ,
  count(*) AS 申請,
  count(*) FILTER (WHERE status IN ('認証済み', '本入会')) AS 認証済み以上,
  count(*) FILTER (WHERE status = '本入会') AS 本入会,
  round(100.0 * count(*) FILTER (WHERE status = '本入会') / count(*), 1) AS 本入会率
FROM provisional
GROUP BY 1
ORDER BY 申請 DESC;
```

## 3. `src` 別の仮入会数と本入会率

コードごとの配布場所は [発行済みコードの一覧](./src.md#発行済みコードの一覧) で確認します。キャンパス別・媒体別にまとめたいときは、`GROUP BY` から `src_code` を外してください。

```sql
SELECT
  coalesce(src_code, '-') AS コード,
  src_campus AS キャンパス,
  src_media AS 媒体,
  count(*) AS 申請,
  count(*) FILTER (WHERE status IN ('認証済み', '本入会')) AS 認証済み以上,
  count(*) FILTER (WHERE status = '本入会') AS 本入会,
  round(100.0 * count(*) FILTER (WHERE status = '本入会') / count(*), 1) AS 本入会率
FROM provisional
GROUP BY src_code, src_campus, src_media
ORDER BY 申請 DESC;
```

## 4. 探索手段（Q1）の選択率（所属別）

分母は Q1 に答えた人です。「サークルまとめアカウント（Instagram等）」の行を所属ごとに比べます（読み方の注意は [分析の注意点](./README.md#分析の注意点)）。

```sql
SELECT
  p.affiliation AS 所属,
  choice AS 選択肢,
  count(*) AS 選んだ人,
  answered.n AS "Q1の回答者",
  round(100.0 * count(*) / answered.n, 1) AS 選択率
FROM provisional p
CROSS JOIN LATERAL jsonb_array_elements_text(p.survey -> 'circle_search_channels') AS choice
JOIN (
  SELECT affiliation, count(*) AS n
  FROM provisional
  WHERE jsonb_typeof(survey -> 'circle_search_channels') = 'array'
  GROUP BY affiliation
) answered ON answered.affiliation = p.affiliation
WHERE jsonb_typeof(p.survey -> 'circle_search_channels') = 'array'
GROUP BY p.affiliation, choice, answered.n
ORDER BY p.affiliation, 選んだ人 DESC;
```

## 5. アンケートの回答状況

```sql
SELECT
  survey_state AS 回答状況,
  count(*) AS 件数,
  round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS 割合
FROM provisional
GROUP BY survey_state
ORDER BY 件数 DESC;
```

- **全体を飛ばした**: 「回答せずに進む」を押した。
- **何も選ばずに送信**: 「回答して認証コードを送信」を押したが、どの設問にも答えていない。
- **一部だけ回答** / **すべて回答**: 4 問のうち答えた数で分ける。
- **アンケートなし**: アンケートの導入（#309）より前の申請、または不正な値として捨てられた申請。

## 6. 本入会での照合の方法別の件数

このクエリだけは共通部分を使いません（単独で実行します）。

```sql
SELECT
  match_method AS 照合の方法,
  count(*) AS 件数,
  round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS 割合
FROM member_survey_responses
WHERE survey_version = '2027-v1'
  AND created_at >= TIMESTAMPTZ '2027-01-01 00:00:00+09'
GROUP BY match_method
ORDER BY 件数 DESC;
```

- `email`: 大学メールで仮入会と照合できた。`name_department`: 氏名＋学部学科で照合できた（誤って紐づく可能性がある）。`none`: 照合できなかった（補完の設問を表示した）。
- 本入会のアンケートはメール認証より前に保存されるため、本入会の手続きを途中でやめた人も含まれます。
