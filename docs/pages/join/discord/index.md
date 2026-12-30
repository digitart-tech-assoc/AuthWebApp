## 概要

`/join/discord` は、仮入会の「Discord で参加」の結果を表示するページです（#347）。仮入会のメール認証を終えた人が Discord で許可すると、申請と Discord アカウントを結び付けてサーバーに追加し、この画面に戻ります。

## 流れ

1. メール認証の完了画面（`InvitePanel`）の「Discord で参加」が、`POST /auth/login/discord/join` に結び付け用のトークンを送る（URL に残さないため、フォームで送る）
2. トークンを Cookie（`join-link`。httpOnly・`/auth` だけ・15 分）に入れ、`guilds.join` を加えて Discord の認可に進む。通常のログインのスコープは変えない
3. `/auth/callback` が Discord のアクセストークン（`provider_token`）を受け取り、`POST /api/v1/join/discord` に渡す
4. 結果を `result` に入れて、この画面に転送する

- `provider_token` は Backend に渡すだけで、保存しない。Supabase のライブラリがセッションの Cookie に入れるため、除いたセッションで保存し直す
- ほかのサイトから他人のトークンで認可を始めさせられないよう、1 は自サイトの画面からの送信だけを受け付ける
- 認可が終わると、Discord でログインした状態になる

## 表示

| `result` | 意味 | 表示 |
|---|---|---|
| `joined` | 結び付けて参加した（参加済みを含む） | 参加した旨（緑） |
| `linked` | 結び付けたが、サーバーに追加できなかった | メールの招待リンクを案内（橙） |
| `failed`・不明な値 | 許可しなかった、トークンの期限切れ、通信エラーなど | メールの招待リンクを案内（赤） |
| `email_required` | Discord アカウントにメールアドレスがない | メールの招待リンクを案内（赤） |

招待リンクだけで参加した人は、申請と結び付きません（`linked` の人を除く）。

## 仕様API

- `POST /api/v1/join/discord`（[入会申請 API 仕様](../../../api/v1/join.md#post-apiv1joindiscord)）
