## 概要

本入会フォーム（`/join/member`）は、正式メンバーとしての登録を行う5ステップ詳細フォームページです。学生情報の入力・確認、アンケート回答、OTP認証を経て、最終的にメンバーとして登録されます。サーバーアクション、useEffect、複数のステップコンポーネントで構成されています。

## 主要要件

- 5 ステップの段階的フォーム
- 学生情報（学生番号・氏名・ふりがな・学部・性別・電話番号）入力
- サークル活動に関するアンケート
- OTP（メール認証）確認
- 完了画面表示

## 非機能要件

- クライアントコンポーネント（React フック使用）
- サーバーアクション統合
- ステップ間の状態管理
- エラーハンドリング
- 適格性チェック（eligibility）

## 画面構成

UI 刷新済みの画面です（[UI 設計方針](../../../frontend/ui-design-policy.md)）。ルートの旧ヘッダーは表示せず、`member/layout.tsx` が共通の枠（`components/site/SiteShell.tsx`）を表示します。

| 領域 | 内容 |
|-----|------|
| ヘッダー・フッター | 刷新済み画面の共通部品。現在地は「入会手続き」 |
| ページ見出し | ステップ表示（`STEP 02 / 05 · 個人情報入力`）、見出し、説明文 |
| 本体 | 現在のステップのパネル。アンケートの保存や初期化に失敗したときのエラーはパネルの下に表示する |
| 補足欄 | 「手続きの流れ」（完了したステップと現在地。`_components/StepList.tsx`）と、お問い合わせフォーム（`/contact`）への案内。入力内容を失わないよう別タブで開く |

画面幅 `lg`（1024px）以上では本体と補足欄を横に並べ、それ未満では縦に積む。

画面写真は [入会手続きガイド](../../../manuals/join-guide.md#4-本入会の手順) を参照。

## 必要項目・操作

### 5 ステップ構成

#### Step 1: 適格性確認
- ページロード時に `checkEligibility()` 実行
- 本入会可能か判定
- 不可の場合：詳細ガイダンス表示

#### Step 2: 基本情報入力
| 項目 | 型 | 必須 | 説明 |
|-----|-----|------|------|
| 学生番号 | string | ○ | 8 桁（`/^(?:[Aa]?\d{7}\|[1234S][A-Za-z0-9]{7})$/`。Backend と同じ形式） |
| 氏名 | string | ○ | 姓名 |
| ふりがな | string | ○ | しめい |
| 学部 | select / string | ○ | 所属学部（学科）。選択肢は学生番号の学科コードで絞り込む。選択肢にない場合は最下部の「その他（手入力）」を選び、テキストで入力する（100 文字以内、前後の空白は除去）。既存の値が選択肢にない場合は「その他（手入力）」として復元する |
| 性別 | select | × | 男性/女性/その他 |
| 電話番号 | string | ○ | 連絡先 |

#### Step 3: アンケート回答
| 設問 | 選び方 |
|------|--------|
| 1. Digitartの認知経路 | いくつでも |
| 2. サークルの認知経路 | いくつでも |
| 3. Discordへの参加経路 | 1つ選択 |
| 4. 希望する活動分野 | いくつでも |
| 5. 活動目的 | いくつでも |

- 選択肢はチップ（枠付きのボタン）を 2 列で並べる。設問名の横に選び方のバッジを表示する
- 「その他」の入力欄は「その他」を選んだときだけ開く。選んだのに未記入なら「次へ」を押せない。選択を外した後に残った記入は送らない
- ボタン直上にプライバシーポリシー同意文面（`PrivacyConsentNotice`、`action="次へ進む"`、`/privacy` を別タブで開くリンク付き）を表示

#### Step 4: OTP 認証
- 登録メールアドレスにOTPを送信
- 6 桁OTPコード入力
- 認証確認
- ボタン直上にプライバシーポリシー同意文面（`PrivacyConsentNotice`、OTP 送信前は `action="確認コードを送信"`、送信後は `action="認証"`、`/privacy` を別タブで開くリンク付き）を表示

#### Step 5: 完了画面
- 仮入会完了メッセージ
- 次のステップへのナビゲーション（`/roles` など）

### アクセス制御
| 状態 | 動作 |
|------|------|
| 未認証 | `/login` へリダイレクト |
| 本入会不可 | Step 1 で詳細ガイダンス表示 |
| 本入会可 | Step 2 へ進む |

## 操作

1. **ページロード**
   - `checkEligibility()` 呼び出し
   - `getStudentProfile()` で既存情報取得
   - 適格性判定

2. **Step 1 → Step 2**
   - 「次へ」ボタン クリック
   - 基本情報入力フォーム表示

3. **Step 2: 基本情報入力 → Step 3**
   - 全項目入力（必須項目）
   - 「次へ」ボタン クリック
   - アンケート画面へ

4. **Step 3: アンケート → Step 4**
   - アンケート選択肢を選択
   - 「次へ」ボタン クリック
   - OTP 送信プロセス開始

5. **Step 4: OTP 認証 → Step 5**
   - OTP コード入力
   - 「認証」ボタン クリック
   - OTP 検証成功後、完了画面表示

6. **Step 5: 完了**
   - 完了メッセージ表示
   - 「ロール管理へ」ボタン → `/roles` へ遷移

### 戻る機能
- Step 2 から Step 1 へ戻る
- Step 3 から Step 2 へ戻る
- Step 4 から Step 3 へ戻る

## 仕様API

### 1. Server Action: checkEligibility
**ファイル**: `/frontend/src/actions/studentRegistration.ts`

バックエンド `POST /api/v1/student/validate-eligibility` を呼び出し、Discord 連携・仮入会・部費支払いの 3 条件を検証。未ログインのときは `null` を返し、ページが `/login` へ移動させる。

```typescript
interface EligibilityCheckResult {
  is_discord_linked: boolean;
  is_pre_member: boolean;
  is_paid: boolean;
  can_register: boolean;
  reason?: string;
}
```

### 2. Server Action: getStudentProfile / submitStudentProfile
**ファイル**: `/frontend/src/actions/studentRegistration.ts`

- 取得: `GET /api/v1/student/profile`
- 登録・更新: `POST /api/v1/student/profile`

```typescript
interface StudentProfile {
  student_number: string;
  name: string;
  furigana: string;
  department: string;
  gender?: string | null;
  phone: string;
}
```

### 3. Server Action: sendOTP / verifyOTP
**ファイル**: `/frontend/src/actions/studentRegistration.ts`

- OTP 送信: `POST /api/v1/student/otp/send`
  - リクエスト: `{ student_number: string, name: string }`
  - レスポンス: `{ email_aoyama: string, expires_in_seconds: number }`
- OTP 検証: `POST /api/v1/student/otp/verify`
  - リクエスト: `{ code: string }`
  - レスポンス: `{ verified: boolean }`

### 4. POST /api/survey
アンケート回答保存（フロントエンド Route Handler 経由）

**リクエスト**
```json
{
  "answers": {
    "q1": "...",
    "q2": "..."
  }
}
```

## 関連DB

- `student_profiles`: 学生基本情報、大学メール認証状況、提出日時
- `member_survey_responses`: アンケート回答データ（JSON）
- `otp_records`: 在学生メール認証用 OTP コードと検証状態
- `user_memberships`: 仮入会（pre_member）およびメンバーシップ管理
- `paid_invitations`: 入会費支払い照合レコード

## 備考

- 既に学生プロフィールが登録済みの場合はフォームに初期値をプリフィル。
- 適格性判定で 3 条件（Discord連携、仮入会ロール、入会費支払い）が揃っていない場合は Step 1 で詳細案内を表示。
- 本入会完了後、Discord Bot の自動同期または次回ログインによって正式メンバーロールが付与されます。
- 大学メールに認証メールが届かない不具合への暫定対応として、Step 4 の OTP 送信後に案内（`UniversityMailNotice`）を表示し、お問い合わせフォーム（`/contact`）へ誘導する。不具合の解消後に削除する。

## 実装メモ

- `FormState` で各ステップの入力値・バリデーション状態を一元管理
- ステップコンポーネント: `FormStep1Eligibility`, `FormStep2Input`, `FormStep3Survey`, `FormStep4OTP`, `FormStep5Complete`
- アンケートの各設問は `_components/SurveyQuestion.tsx`（チップ型の選択肢と、「その他」を選んだときだけ開く自由記入）を使う。選んだ・外したときの選択状態は `_components/surveySelection.ts` で決める（単一選択・複数選択・上限・他と同時に選べない選択肢）
- 完了後は `/roles` への誘導ボタンを設置

