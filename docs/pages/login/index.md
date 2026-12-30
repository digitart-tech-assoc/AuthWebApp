## 概要

ログインページ（`/login`）は Discord 認証の入口です。Supabase を使用した Discord OAuth フローを開始し、ユーザーを Discord 認証ページへ誘導します。認証失敗時はエラーメッセージを表示します。

## 主要要件

- Discord OAuth 認証フロー開始
- 認証後のコールバック先（`callbackUrl`）を指定可能
- 認証失敗時のエラーハンドリング
- 認証コード交換とセッション作成
- アクセス権限がない場合のリダイレクト

## 非機能要件

- 完全サーバーサイドレンダリング
- セッション情報は Supabase クッキーで管理
- 認証状態の永続化

## 画面構成

UI 刷新済みの画面です（[UI 設計方針](../../frontend/ui-design-policy.md)）。ルートの旧ヘッダーは表示せず、`login/layout.tsx` が共通の枠（`components/site/SiteShell.tsx`）を表示します。

| 領域 | 内容 |
|-----|------|
| ヘッダー・フッター | 刷新済み画面の共通部品。現在地の表示はなし |
| ログインのカード（上段） | 英字ラベル「SIGN IN」、見出し「会員ログイン」、説明文 |
| ログインのカード（下段） | エラーメッセージ（あるときだけ。赤の `role="alert"`）、「Discord でログイン」ボタン（Discord の青）、「Digitart が Discord から受け取る情報」（ユーザー名・アイコン・ユーザー ID、メールアドレス。パスワードやメッセージは受け取らない旨も書く）、プライバシーポリシー同意文面 |
| カードの下 | 会員でない方向けの入会手続き（`/join`）へのリンク |

カードは最大幅 440px（`max-w-110`）の 1 列で、画面の中央に置く。受け取る情報は、Supabase の Discord 連携が要求する既定のスコープ（`identify`・`email`）と、プライバシーポリシーの「Discord 連携および会員管理を通じて取得する情報」に合わせている（スコープを変えるときは、この表示とプライバシーポリシーも直す）。仮入会の「Discord で参加」だけは `guilds.join` も要求する（[`/join/discord`](../join/discord/index.md)）。

画面写真は [ログイン・初期設定ガイド](../../manuals/getting-started.md#1-ログインする) を参照。

## 必要項目・操作

### クエリパラメータ
| パラメータ | 型 | 必須 | 説明 |
|-----------|-----|------|------|
| `callbackUrl` | string | × | 認証成功後の遷移先。デフォルト `/roles`。自サイト内のパスのみ有効で、外部サイトを指す値はデフォルトに置き換える |
| `error` | string | × | エラーコード。`auth_callback_error`, `discord_email_required` など |

### エラーメッセージ
| error コード | メッセージ |
|-----------|----------|
| `auth_callback_error` | 認証に失敗しました。もう一度お試しください。 |
| `discord_email_required` | Discord アカウントにメールアドレスが登録されていないため、ログインできません。 |
| その他 | エラーが発生しました。 |

## 操作

1. **ページ表示時**
   - エラーメッセージがあれば表示
   - Discord ログインボタンと、その下にプライバシーポリシー同意文面（`PrivacyConsentNotice`、`action="ログイン"`、`/privacy` を別タブで開くリンク付き）を表示
   - Discord から受け取る情報を表示

2. **Discord ログインボタン クリック**
   - `/auth/login/discord?callbackUrl=...` へリダイレクト
   - ユーザーを Discord 認可画面へ誘導

3. **ログイン処理**
   - Discord より OAuth コードを取得
   - `/auth/callback?code=...` でセッション交換
   - セッション作成後、`callbackUrl` へリダイレクト

## 仕様API

利用API：なし（SSR レンダリングのみ）

## 関連DB

- Supabase `auth` テーブル（セッション管理）

## 備考

- Discord アカウントにメールアドレスが登録されていない場合、ログインは失敗します
- `callbackUrl` のデフォルト値は `/roles`（ロール管理ページ）
- 本ページは未認証ユーザー向け

## 実装メモ

- エラーメッセージの条件分岐で `error` パラメータをチェック
- `callbackUrl` はURL エンコーディング必須
- Supabase OAuth は Discord との通信時にネットワーク遅延の可能性あり
