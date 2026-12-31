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

PR と `main` への push では、GitHub Actions（`.github/workflows/maintenance-worker.yaml`）が同じ内容を実行する。

```bash
cd maintenance-worker
npm ci
npm test
npx wrangler deploy --dry-run   # 設定とビルドの確認のみ。反映はしない
```

## wrangler の更新

版は `package.json` と `package-lock.json` で固定し、Dependabot が更新の PR を作る。マージすると本番へのデプロイも動くため、自動マージにはせず、マージ後に下の「デプロイ」の確認をする。

`package.json` の `overrides` では、wrangler が間接的に使う `ws` を脆弱性の修正版に固定している（wrangler 4.177.0 が使う miniflare は、脆弱性のある `ws` 8.23.1 を指定している）。wrangler の更新で miniflare が `ws` 8.23.4 以上を使うようになったら、`overrides` を消す。

## デプロイ

`main` にマージすると、Cloudflare Workers Builds の Git 連携がテストを実行し、成功したときだけ本番へデプロイする。結果は GitHub のコミットのチェックに表示される。

本番の全リクエストがこの Worker を通るため、マージ後はトップページの表示、ログイン、フォームの表示を確認する。

### Git 連携の設定

Digitart の Cloudflare アカウントのダッシュボードで、Workers & Pages → `authwebapp-maintenance-worker` → Settings → Builds → Connect から設定する。

| 項目 | 値 |
|---|---|
| リポジトリ | `digitart-tech-assoc/AuthWebApp` |
| 本番ブランチ | `main` |
| 本番以外のブランチ（プレビュー）のビルド | 無効（レビュー前のコードを、API トークンのある環境で動かさないため） |
| ルートディレクトリ | `maintenance-worker` |
| ビルドコマンド | `npm test` |
| デプロイコマンド | `npx wrangler deploy`（`package-lock.json` で固定した版が使われる） |
| Build watch paths（include） | `maintenance-worker/*` |

### 上限を超えたときの動作

Worker の Route 設定で、上限超過時の動作を **Fail open** にする。無料プランの上限（1 日 10 万リクエスト。同じアカウントの Worker の合計）を超えても、Worker を通さずにサイトを表示できる。

### 手動でのデプロイ

Git 連携が使えないときは、`maintenance-worker` で `npm ci` を実行してから、`npx wrangler login` で Digitart のアカウントにログインし、`npx wrangler deploy` を実行する。

## 切り戻し

- **前の版に戻す**: ダッシュボードの Deployments から以前のバージョンに戻し、`main` でも該当の変更を revert する。
- **Worker を外す**: ダッシュボードで Route `auth.digitart.jp/*` を削除する。リクエストは VPS へ直接届くようになる。次のデプロイで Route が作り直されるため、外したままにするときは Settings → Builds で Git 連携も切断する。
