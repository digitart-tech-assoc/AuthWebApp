# Discord Bot 要件定義・アーキテクチャ (discord.py)

## 1. 概要
discord.py (Python 3.11+) をベースに、FastAPI による内部受信用 HTTP サーバーを並列稼働（Hypercorn / asyncio）させる Bot サービスです。
バックエンド（FastAPI）からの指示を受け、Discord サーバー内のロール差分同期（Reconciliation）や通知を実行します。

---

## 2. 主要機能・責務

1. **同期指示の受付 (`POST /internal/sync`)**:
   - バックエンドからの内部同期要求を `Authorization: Bearer <SHARED_SECRET>` で認証。
   - バックグラウンドでロール差分同期タスク（`run_reconcile`）をキック。
2. **ヘルスチェック (`GET /internal/health`)**:
   - コンテナオーケストレーション（Kubernetes / Docker）用の稼働確認エンドポイント。
3. **ロール差分同期 (Reconciliation)**:
   - バックエンドの内部エンドポイント（`GET /api/v1/members/internal/lists`）から最新のメンバーおよび仮入会者リストを取得。
   - Discord REST API（`/guilds/{guild_id}/members/{user_id}/roles/{role_id}`）を用いて、`PRE_MEMBER_ROLE_ID`・`MEMBER_ROLE_IDS`・`SUB_USER_ROLE_IDS` の付与・剥奪を最小限の呼び出しで実行。先に全メンバーの現在のロールを取得し、変更が必要な人にだけ送る（#229）。取得できない場合は対象者全員に送る。
   - DB（`user_memberships`）を正とし、各リストのユーザーにロールを付与する。
     - `member_list`: `MEMBER_ROLE_IDS` を付与し、`PRE_MEMBER_ROLE_ID` を外す。
     - `sub_user_list`: `SUB_USER_ROLE_IDS`（sub垢 ロール）を付与し、`PRE_MEMBER_ROLE_ID` を外す。`MEMBER_ROLE_IDS` は付与しない（member と sub垢 の両方を持つ状態は正常ではないものとして扱う。#251）。
     - `pre_member_list`（メンバー・sub_user を除く）: `PRE_MEMBER_ROLE_ID` を付与する。
   - リストにいないユーザーのロールは外さない。DB の割り当て（`role_member_assignments`）に合わせて外すのは `POST /api/v1/roles/push` の役割（Bot が操作できないロールは対象外で、`POST /api/v1/roles/members/sync` が Discord の状態を DB の割り当てに取り込む。#239）。
   - 実際に付け外ししたロールを `POST /api/v1/members/internal/role-audit-logs` に送り、監査ログに記録する（#229）。push から起動されたときは push と同じ `request_id` で記録する。記録は裏で送り、応答を待たせない。記録に失敗しても付け外しは取り消さず、通信エラーと 5xx のときは 5 秒・30 秒・120 秒後に送り直す（送り終わる前に Bot が止まると、その分は失われる）。現在のロールを取得できなかったときは、実際に変わったか分からないため記録しない。
   - 現在のロールの取得が 429 のときは、`retry_after` だけ待って最大 3 回再試行する（1 回の待ちは 10 秒まで）。
   - reconcile とサーバー参加時の付与は 1 つずつ実行する。重なると、1 回の変更を両方が記録するため。待ち時間が延びて push 側の待ち時間（10 秒）を超えても、reconcile は最後まで続く。ただし、サーバー参加時に待つのは 3 秒までで、超えたら付与を優先して先に進む（その間は、同じ変更が二重に記録されることがある）。会員種別は、待った後に確認する。
   - 処理結果（成功・失敗件数、エラー理由）を JSON レスポンスとして返却・ログ出力。
4. **サーバー参加時の登録とロール付与 (`on_member_join`)**:
   - 先に `POST /api/v1/members/pre_member/register` を呼び、応答の `result.membership_type` で付けるロールを決める（#342・#383）。

     | `membership_type` | 付けるロール |
     | :--- | :--- |
     | `pre_member` | `PRE_MEMBER_ROLE_ID` |
     | `sub_user`（登録済みのサブアカウント。手作業で sub垢 を付けた人の再参加を含む） | `SUB_USER_ROLE_IDS`。pre-member ロールは付けない |
     | `member`（再参加した会員） | `MEMBER_ROLE_IDS`。pre-member ロールは付けない。会員種別以外のロール（自分で付けたロールなど）は次の push で、割当に合わせて付く |
     | `obog`（再参加した OB/OG。#368） | `OBOG_ROLE_IDS`。pre-member ロールは付けない |
     | `former`（別のアカウントに統合した、前のアカウント。#429） | 付けない |
     | 確認できない（Backend のエラー・タイムアウトなど） | `PRE_MEMBER_ROLE_ID` |

   - ロールは 1 件ずつ付け、途中で失敗しても残りを続ける。新しく付いたロールを、差分同期と同じ API で監査ログに記録する（#229）。
5. **admin ロールの変更の通知 (`on_member_update` / `on_raw_member_remove`)**（#252）:
   - `ADMIN_ROLE_IDS` のロールが付いた・外れたとき、または誰かがサーバーを抜けたときに、`POST /api/v1/members/internal/admin/sync` を呼ぶ。Backend が Discord の状態を取り直し、`user_memberships` の `admin` の行を合わせる。
   - 送るのは Discord ID と、退出の通知かどうか（`left_guild`）だけ。ほかのロールや表示名の変更では通知しない。
   - 退出は `on_raw_member_remove` で受け取る。`on_member_remove` は、Bot のキャッシュにいない人（起動直後など）の退出では呼ばれないため使わない。
   - 通信エラー・タイムアウト・5xx の場合は、5 秒・30 秒・120 秒の間隔を空けて最大 3 回送り直す。400 などの設定の誤りは送り直さない。それでも失敗した場合はログに残す。
   - Bot の停止中や再接続中の変更と、Bot のキャッシュにいない人（起動直後など）の admin ロールの変更は検知できない（`on_member_update` が呼ばれないため）。これらと、送り直しても失敗した通知は、次の照合で直す。
   - Discord の Developer Portal で、Bot の Server Members Intent が有効になっている必要がある。
6. **admin の照合 (`admin_reconcile`)**（#404）:
   - 起動時・再接続時（`on_ready`）と 1 時間ごとに `POST /api/v1/members/internal/admin/reconcile` を呼ぶ。Backend が全員分の `admin` の行を Discord の状態に合わせる。
   - 失敗した場合は、5. と同じ条件と間隔で送り直す。それでも失敗した場合はログに残し、次の照合で直す。すぐに直すときは、管理画面の「Discord から同期」を使う。
   - 開発環境でも Bot が Discord に接続していれば動く。`dev_switch_role.py admin` で付けた admin は、Discord で admin ロールを持っていなければ照合で外れる。
7. **進級・卒業の確認の回答ボタン (`on_interaction`)**:
   - ボタンの投稿は Backend が行う（[api/v1/year-end.md](./api/v1/year-end.md)）。Bot は、`custom_id` が `year_end:<年度>:<回答>` のボタンだけを処理する（`app/year_end.py`）。
   - 押した人の Discord ID と回答を `POST /api/v1/year-end/internal/answer` に送り、結果を本人にだけ見える返信で伝える。対象者かどうかと締め切りは Backend が判断する。
   - `DISCORD_GUILD_ID` 以外のサーバーで押されたボタンには、応答も保存もしない。開発と本番のサーバーで同じ Bot を使っていても、もう一方の回答を横取りしないようにするため（#461）。
   - 必要な情報はすべて `custom_id` に入っているため、Bot を再起動しても、起動前に投稿したボタンを使える。
   - お知らせと回答ボタンのロールへのメンションで通知を届けるには、投稿先のチャンネルで Bot に「メッセージを送信」と「@everyone、@here、全てのロールにメンション」の権限が必要（後者は、対象のロールの「このロールに対して@mentionを許可する」がオンなら不要）。
8. **制約・例外処理**:
   - Bot 自身の最上位ロールより上位のロールは Discord の仕様上操作不可。
   - レート制限（HTTP 429）や Discord API エラー時は適切にハンドリングし、サマリーにエラー詳細を記録。

---

## 3. 必要な環境変数（Discord Bot）

環境変数は [`.env.example`](../.env.example) に準拠します：

| 環境変数 | 必須 | 説明 |
| :--- | :---: | :--- |
| `DISCORD_TOKEN` | ○ | Discord Bot トークン |
| `DISCORD_GUILD_ID` | ○ | 対象 Discord サーバー（ギルド）の ID |
| `BACKEND_URL` | ○ | バックエンド API の URL（例: `http://backend:8000`） |
| `SHARED_SECRET` | ○ | 内部サービス間通信用シークレット。16文字以上。`BOT_ENV=production` で未設定または16文字未満の場合は起動しない（それ以外の環境では警告のみ） |
| `BOT_ENV` | - | 稼働環境（`production`, `development` 等）。本番の k8s では `production` を設定する |
| `PRE_MEMBER_ROLE_ID` | ○ | 仮入会者ロールの Discord ロール ID |
| `MEMBER_ROLE_IDS` | ○ | 正式メンバーロールの Discord ロール ID（カンマ区切りで複数指定可） |
| `ADMIN_ROLE_IDS` | ○ | admin ロールの Discord ロール ID（カンマ区切りで複数指定可）。未設定の場合、admin ロールの付け外しを Backend に通知しない |
| `SUB_USER_ROLE_IDS` | | sub垢 ロールの Discord ロール ID（カンマ区切りで複数指定可）。未設定の場合、sub垢 ロールは付与しない |
| `OBOG_ROLE_IDS` | | OB/OG ロールの Discord ロール ID（カンマ区切りで複数指定可）。未設定の場合、再参加した OB/OG にロールを付けない |

---

## 4. 運用・検証要件
- Pod は Kubernetes 上で `ReplicaSet: 1`（二重起動による多重同期防止）。
- livenessProbe / readinessProbe に `GET /internal/health` を設定。
- 構文・コンパイル検証: `python -m compileall app/`
- テスト: `python -m unittest discover -s tests -t .`（`discord-bot/` で実行。標準ライブラリの `unittest` を使う）
- 依存パッケージ: 使う版は、間接的に入るものも含めて `requirements.txt` に固定している。直接編集せず、`requirements.in` を編集して、`discord-bot/` で次を実行する（くわしくは [backend.md の「依存パッケージの更新」](./backend.md#依存パッケージの更新)）
  ```bash
  docker run --rm -v "$PWD:/w" -w /w python:3.11-slim sh -c "pip install -q pip-tools && pip-compile -q --strip-extras requirements.in"
  ```
- 動作確認: `docker compose up --build` で Docker 環境を立ち上げて実施


