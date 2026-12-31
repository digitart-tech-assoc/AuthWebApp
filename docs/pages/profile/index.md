## 概要

プロフィールページ（`/profile`）は、認証済みメンバー向けの学生情報編集ページです。学生番号、氏名、ふりがな、学部、性別、電話番号などの個人情報を管理します。サーバーサイドで認可チェックを行い、メンバー以上の権限がある場合のみアクセスを許可します。

## 主要要件

- 学生プロフィール情報の表示・編集
- ユーザー認証チェック（未認証時はログインへリダイレクト）
- バックエンド認可チェック（`app_role` が member/sub_user/obog/admin であることを確認）
- サブアカウント（sub_user）には学生情報を登録させない（本アカウントと重複するため。保存 API も 403 で拒否する）
- プロフィール情報の取得・更新
- サブアカウントの招待リンクの発行と、紐づくサブアカウントの一覧の表示（member と OB/OG のみ。#346）
- フォームベースのUI（ProfileForm コンポーネント）

## 非機能要件

- サーバーサイドレンダリング
- ルート保護：middleware と SSR 両方で実装
- セッションベース認可（Supabase + バックエンド API）

## 画面構成

UI 刷新済みの画面です（[UI 設計方針](../../frontend/ui-design-policy.md)）。ルートの旧ヘッダーは表示せず、`profile/layout.tsx` が共通の枠（`components/site/SiteShell.tsx`）を表示します。

| 領域 | 内容 |
|-----|------|
| ヘッダー・フッター | 刷新済み画面の共通部品。会員向けのナビの現在地は「プロフィール」 |
| ページ見出し | 見出し「プロフィール」と説明文 |
| フォームのパネル | 「個人情報入力」。保存結果をフォームの上に表示（成功: 緑、失敗: 赤）。画面の外にあるときは、見える位置までスクロールする |
| サブアカウントのパネル | 紐づくサブアカウントの一覧。上限に達していなければ「サブアカを招待」を出し、押すと招待リンクをその場に表示する。member でも OB/OG でもない admin と、一覧を取得できなかったときはパネルを出さない。登録してからサーバーに参加するまでは名前が分からないため、Discord ID と「サーバーに未参加の可能性があります」を出す。解除のボタンはない |
| 退学・転出の届け出（`LeaveNotice.tsx`） | 会員（`member` の行がある人）にだけ表示する。「OB/OG として残る」か「退会する」を選んで届け出る。届け出の後は取り消しもできる（#357）。フォームは [/year-end](../year-end/index.md) と共通の `components/forms/YearEndNoticeForm.tsx` |

画面写真は [プロフィール管理](../../manuals/profile-guide.md#2-プロフィールを登録編集する) を参照。

## 必要項目・操作

### プロフィール編集項目
| 項目 | 型 | 必須 | 説明 |
|-----|-----|------|------|
| 学生番号 | string | ○ | 学籍番号 |
| 氏名 | string | ○ | 姓名 |
| ふりがな | string | ○ | 氏名のふりがな |
| 学部 | string | ○ | 所属学部 |
| 学年 | select | × | 課程（学生番号の先頭の文字）で選べる学年が変わる。学生番号を変えると「学生番号から自動で設定」になり、保存時に Backend が計算する（#350） |
| 性別 | select | × | 男性/女性/その他 |
| 電話番号 | string | × | 連絡先電話番号 |

### アクセス制御
| ユーザー状態 | 動作 |
|-----------|------|
| 未認証 | `/login?callbackUrl=%2Fprofile` へリダイレクト |
| 認証済みだが member/sub_user/obog/admin ではない | `/login?callbackUrl=%2Fprofile` へリダイレクト |
| member/obog/admin | ページ表示、プロフィール編集可能 |
| sub_user | フォームを出さず、本アカウントで登録・修正するよう案内する。会員向けのナビにも「プロフィール」を出さない（#341） |

## 操作

1. **ページアクセス時**
   - Supabase より現在ユーザー情報を取得
   - 未認証の場合：ログインページへリダイレクト
   - バックエンド `/api/v1/auth/me` より `app_role` を取得
   - `app_role` が member/sub_user/obog/admin でない場合：ログインページへリダイレクト
   - `app_role` が sub_user の場合：プロフィールを取得せず、案内だけを表示

2. **プロフィール表示**
   - 既存プロフィールがあれば取得して表示
   - 初回アクセス時は空フォーム

3. **情報編集・保存**
   - フォーム入力フィールドで編集
   - 保存ボタン直上にプライバシーポリシー同意文面（`PrivacyConsentNotice`、`action="保存"`、`/privacy` を別タブで開くリンク付き）を表示
   - 保存ボタン クリック
   - `ProfileForm` コンポーネントが Server Action `updateStudentProfile` で `POST /api/v1/student/profile` へ送信（403 のときは、サブアカウントでは登録できないことを表示）
   - 会員が学生番号を変えたときは、保存 API が 400 を返す。`VerifyNumberModal.tsx` を開き、新しい大学メールに認証コードを送る。認証できたら保存し直す。キャンセルしたら保存しない（#359）
   - 入学年度がまだ始まっていない学生番号に変えたときは、保存 API が 409 を返す。認証には進まず、4 月以降に登録するよう案内する（#359）
   - 学生番号の課程（先頭の文字）が保存済みの番号から変わったときは、学部学科を空にして選び直してもらう（番号から 1 つに決まるときは自動で入れる。#359）

4. **サブアカウントの招待**
   - 「サブアカを招待」で招待リンクを発行し、「リンクをコピー」でコピー
   - リンクは 1 回だけ使え、30 分で期限が切れる。ページを読み込み直すと再表示できないため、必要なら発行し直す（前のリンクは使えなくなる）
   - Backend に sub垢 のロール ID が設定されていないとき（`not_configured`）は発行できない。管理者への連絡を案内する（#419）
   - リンクを開いた後の流れは [サブアカウントの登録](../sub-account/index.md) を参照

## 仕様API

サブアカウントの一覧と招待の発行は [サブアカウント API 仕様](../../api/v1/sub-accounts.md) を参照。

### GET /api/v1/auth/me
認可ヘッダ付きで呼び出し、ユーザー権限情報を取得

**レスポンス**
```json
{
  "app_role": "member" | "sub_user" | "admin" | "obog" | "pre_member" | "none",
  "discord_id": "string | null",
  "display_name": "string",
  "avatar": "string"
}
```

### サーバーアクション：getStudentProfile
**ファイル**: `/frontend/src/actions/studentRegistration.ts`

```typescript
async function getStudentProfile(): Promise<StudentProfile | null>
```

**レスポンス**
```typescript
interface StudentProfile {
  student_number: string;
  name: string;
  furigana: string;
  department: string;
  gender?: string | null;
  phone: string;
  grade?: number | null; // 学年（null は未設定）
}
```

## 関連DB

- `student_profiles` テーブル（バックエンド）
- `users` テーブル（Supabase）

## 備考

- ページは認証済みメンバーのみアクセス可能
- 権限チェックはサーバーサイドで実行（セキュリティ）
- 初回アクセスしたユーザーはプロフィール未登録
- プロフィール更新後は、フォームの上に確認メッセージを表示

## 実装メモ

- `getBackendAuthorizationHeader()` で Authorization ヘッダを自動生成
- `resolveRoleFromBackend()` でバックエンド API から権限を取得
- `ProfileForm` はクライアントコンポーネント（フォーム操作用）
- Tailwind CSS によりスタイリング（[docs/frontend/styling-guide.md](../../frontend/styling-guide.md) 準拠）
