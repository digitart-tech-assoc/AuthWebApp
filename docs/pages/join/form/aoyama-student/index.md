## 概要

在学生向け仮入会フォーム（`/join/form/aoyama-student`）は、青山学院大学の現役学生を対象とした仮入会ページです。学生番号から大学配布メールアドレス（`@aoyama.ac.jp`）を自動導出し、ワンタイムパスワード（OTP）認証を経て仮入会を完了させます。

## 主要要件

- 氏名（姓・名）の入力とバリデーション
- 学生番号の入力（正規表現 `/^[1234S][A-Za-z0-9]{7}$/`）
- 大学メールアドレスの自動導出（頭文字マッピング + `@aoyama.ac.jp`）
- 6 桁ワンタイムパスワード（OTP）モーダルによる即時メール認証
- 認証完了後の Discord サーバー招待リンク案内

## 非機能要件

- クライアントコンポーネント（React state によるリアルタイム導出）
- 学生番号・氏名のリアルタイムバリデーション
- 認証コード入力モーダル（`OTPModal`）によるシームレスな UX

## 画面構成

UI 刷新済みの画面です（[UI 設計方針](../../../../frontend/ui-design-policy.md)）。ルートの旧ヘッダーは表示せず、`aoyama-student/layout.tsx` が共通の枠（`components/site/SiteShell.tsx`）を表示します。

| 領域 | 内容 |
|-----|------|
| ヘッダー・フッター | 刷新済み画面の共通部品。現在地は「入会手続き」 |
| ページ見出し | ステップ表示（`STEP 01 / 03 · 基本情報の入力`。アンケートでは `STEP 02 / 03 · アンケート`）、見出し、「在学生向け」のバッジ、説明文 |
| フォーム（`_components/AoyamaStudentForm.tsx`） | 氏名・学生番号・メールアドレス。項目名の横に「必須」。メールアドレスは入力欄にせず、鍵アイコンと「自動入力」を付けて表示だけする。ボタン直上にプライバシーポリシー同意文面（`PrivacyConsentNotice`、`/privacy` を別タブで開くリンク付き）。「区分選択に戻る」と「次へ」 |
| アンケート（`form/_components/ProvisionalSurveyStep.tsx`） | 「次へ」の後に同じページ内で表示する。任意の 4 問（「アンケートの回答」を参照）と、「← 戻る」「回答せずに進む」「回答して認証コードを送信」 |
| 補足欄 | 「入会の流れ」と、お問い合わせフォーム（`/contact`）への案内 |
| 認証モーダル（`OTPModal`） | ステップ表示（`STEP 03 / 03 · メール認証`）、送信先、認証コードの入力欄、再送。認証成功後は「完了」の表示に切り替わり、「Discord で参加」のボタンと、予備の招待リンクのコピー（`InvitePanel`）を表示する |

画面幅 `lg`（1024px）以上ではフォームと補足欄を横に並べ、それ未満では縦に積む。

画面写真は [入会手続きガイド](../../../../manuals/join-guide.md#3-1-在学生の場合) を参照。

## 必要項目・操作

### フォーム項目
| 項目 | 型 | 必須 | 検証 | 説明 |
|-----|-----|:---:|------|------|
| 氏名（姓・名） | text | ○ | 「姓 名」形式 | 2枠入力から自動結合 |
| 学生番号 | string | ○ | `/^[1234S][A-Za-z0-9]{7}$/` | 8桁の学生番号（先頭は1/2/3/4/S） |
| メールアドレス | email | ○ | 自動導出 | 学生番号から自動生成（表示のみ・編集不可） |

- 学生番号は `metadata.student_id` として送信する（Backend が `join_requests.student_id` に保存する。#366）。
- 質問・連絡事項の入力欄は設けない。補足欄でお問い合わせフォーム（`/contact`）へ誘導する。

### アンケートの回答（#309）
- 「次へ」を押すと、同じページでアンケート（入学予定者向けと共用の `form/_components/ProvisionalSurveyStep.tsx`）に切り替わる。設問と選択肢は `app/join/_components/provisionalSurvey.ts` に持つ（チップ部品は `SurveyQuestion`）

  | 設問 | 選び方 |
  |---|---|
  | 1. サークル探しに使ったもの | いくつでも |
  | 2. Digitart を最初に知ったきっかけ | 1 つ |
  | 3. 仮入会の決め手 | 最大 2 つ |
  | 4. 興味のある分野 | いくつでも（「まだ決めていない」はほかと同時に選べない） |

- 全問任意。「回答せずに進む」は `skipped: true` として送る。「その他」を選んだ設問は記入（200 文字以内）するまで「回答して認証コードを送信」を押せない
- 「← 戻る」で入力画面に戻っても、入力とアンケートの回答は残る。認証モーダルを閉じるとアンケートに戻る
- 回答は `metadata.survey`、流入元（URL の `?s=`）は `metadata.src` として送る。形式は [API 仕様](../../../../api/v1/join.md#アンケートの回答と流入元metadatasurvey--metadatasrc) を参照

### 学生番号からのメール導出仕様 (`buildAoyamaEmail`)
- 先頭文字変換: `1 → a`, `2 → b`, `3 → c`, `4 → d`, `S/s → s`
- 先頭文字の意味:

  | 先頭 | メール | 課程 |
  |---|---|---|
  | `1` | `a` | 学部 |
  | `2` | `b` | 短期大学（推定） |
  | `3` | `c` | 大学院 修士・博士前期課程 |
  | `4` | `d` | 大学院 博士・博士後期課程 |
  | `S` | `s` | 専門職大学院 |

  出典: [AOYAMA-mail(M365)について](https://www.aim.aoyama.ac.jp/mail/aoyama-mail/m365/)、[graduate_abs_2018.pdf（33ページ）](https://www.aoyama.ac.jp/wp-content/uploads/2018/04/graduate_abs_2018.pdf)
- 学部学科の自動選択に使う学生番号の対応表は `frontend/src/lib/validation.ts` の `DEPARTMENTS_FOR_CODE` にある。短期大学（`2`）と統計データサイエンス学環（2027年度新設）は学科コードが未確認のため対応表に含めていない（統計データサイエンス学環は選択肢のみ追加）。
- 後続 7 文字: 小文字化
- ドメイン: `@aoyama.ac.jp`（例: `15823001` → `a5823001@aoyama.ac.jp`）

## 操作フロー

1. **基本情報入力**
   - 氏名（姓・名）を入力
   - 学生番号を入力 → 有効な形式であれば即座にメールアドレスを自動導出・表示
2. **アンケート**
   - 「次へ」を押すとアンケートを表示する。答えて「回答して認証コードを送信」、または「回答せずに進む」を押す
3. **仮入会リクエスト**
   - バックエンド `POST /api/v1/join/request` を呼び出し、導出された大学メール宛に 6 桁 OTP を送信
   - 画面上に `OTPModal` を表示
4. **OTP 認証**
   - 受信した 6 桁の認証コードをモーダルに入力（貼り付けや、OS の自動入力・キーボードの候補でまとめて届いた場合は、数字だけを取り出して各欄に分配し、6 桁そろった時点で検証を開始する）
   - バックエンド `POST /api/v1/join/verify` を呼び出して検証
   - 認証成功時、モーダルを完了の表示に切り替え、Discord への参加を案内する。「Discord で参加」を押すと Discord の認可に進み、結果を [`/join/discord`](../../discord/index.md) に表示する。招待リンク（1 回限り・7 日間有効）は予備として残す

## 仕様API

### 1. POST /api/v1/join/request
仮入会申請・OTP コード発行送信

**リクエスト**
```json
{
  "email": "a5823001@aoyama.ac.jp",
  "confirm_email": "a5823001@aoyama.ac.jp",
  "name": "青山 太郎",
  "form_type": "aoyama-student",
  "metadata": {
    "student_id": "15823001",
    "survey": { "version": "2027-v1", "skipped": true, "...": null }
  }
}
```

**レスポンス**
```json
{
  "id": "req-uuid-1234-5678",
  "email": "a5823001@aoyama.ac.jp",
  "name": "青山 太郎",
  "form_type": "aoyama-student",
  "status": "pending",
  "message": "認証コードをメールアドレスに送信しました。"
}
```

### 2. POST /api/v1/join/verify
OTP コード検証・仮入会完了

**リクエスト**
```json
{
  "join_request_id": "req-uuid-1234-5678",
  "otp_code": "123456"
}
```

**レスポンス**
```json
{
  "status": "verified",
  "message": "メール認証が完了しました。以下のリンクからDiscordサーバーに参加してください。",
  "discord_link_token": "<結び付け用のトークン>",
  "discord_invite_url": "https://discord.gg/xxxxxx"
}
```

## 関連DB

- `join_requests`: 仮入会申請レコード（`email`, `name`, `status`, `metadata`）
- `email_verifications`: ハッシュ化（bcrypt）された OTP コード、有効期限（15分）、試行回数

## 備考
- メール送信には Brevo API を使用。
- 大学メールに認証メールが届かない不具合への暫定対応として、OTP 送信後の `OTPModal` に案内（`UniversityMailNotice`）を表示し、お問い合わせフォーム（`/contact`）へ誘導する。不具合の解消後に削除する。
- OTP 試行回数は最大 5 回でロックアウト。
- 本登録（正式メンバー化）は入会費支払い後に `/join/member` から行います。

