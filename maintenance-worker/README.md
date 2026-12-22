# メンテナンス案内 Worker

`auth.digitart.jp` の手前で動く Cloudflare Worker。ふだんは VPS の応答をそのまま返し、VPS が応答しないときだけ日本語の案内画面を 503 で返す。

## 動作

| VPS からの応答 | 利用者に返すもの |
|---|---|
| 521 / 522 / 523、接続の失敗 | 案内画面 |
| 502 / 503 / 504（JSON 以外。起動途中の ingress など） | 案内画面 |
| 502 / 503 / 504（JSON。アプリが返すエラー） | そのまま |
| 上記以外 | そのまま |

`Accept` に `text/html` を含まないリクエストには、案内画面の代わりに JSON を返す。

VPS が無応答の場合は、Cloudflare が接続を諦める（522）まで約 19 秒かかり、その後に案内画面が出る。

## テスト

```bash
cd maintenance-worker
npm test
npx wrangler@4 deploy --dry-run   # 設定とビルドの確認のみ。反映はしない
```

## デプロイ

本番の全リクエストがこの Worker を通るようになるため、VPS が動いている間に反映し、動作を確認する。

1. Digitart の Cloudflare アカウントで `npx wrangler@4 login` を実行する。
2. `npx wrangler@4 deploy` を実行する。複数のアカウントが表示されたら Digitart を選ぶ。
3. ダッシュボードの Worker の Route 設定で、上限超過時の動作を **Fail open** にする。無料プランの上限（1 日 10 万リクエスト。同じアカウントの Worker の合計）を超えても、Worker を通さずにサイトを表示できる。
4. トップページの表示、ログイン、フォームの表示を確認する。

## 切り戻し

ダッシュボードで Route `auth.digitart.jp/*` を削除する。リクエストは Worker を通らず、VPS へ直接届くようになる。
