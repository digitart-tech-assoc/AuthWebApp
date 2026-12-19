## 概要

ロール管理ページ（`/roles`）は Discord ロール管理の中核ページです。member/sub_user/obog/admin ユーザーがロール構成を確認・編集し、Discord サーバーと同期します。member/sub_user/obog は同じ権限を持ち、自分の権限のみ表示します。admin 権限はアコーディオン形式で全ロール編集可能です。

## 主要要件

- ロールマニフェスト（構成）の取得・表示
- メンバー権限と管理者権限で異なるUI表示
- ロール同期（バックエンド → Discord）
- ロール Push（マニフェスト更新 → Discord 同期）
- 操作結果（同期成功/失敗）のフィードバック表示

## 非機能要件

- サーバーサイドレンダリング
- ルート保護：middleware と SSR 両方で実装
- セッションベース認可
- UI 刷新済みの画面（[UI 設計方針](../../frontend/ui-design-policy.md)）。ルートの旧ヘッダーは表示せず、`roles/layout.tsx` が共通の枠（`components/site/SiteShell.tsx`）を表示する。会員向けのナビの現在地は「ロール管理」（管理者）／「マイロール」（それ以外）
- Discord 送信（push）後のリロード時に、Query パラメータで受け取った結果をステータスバナーで表示する（5 秒で自動的に消え、パラメータは URL から削除する）

## 必要項目・操作

### ページに表示される情報
| 項目 | 表示対象 | 説明 |
|-----|---------|------|
| ユーザー名 | 全員 | Discord 表示名・アバター |
| 現在の権限 | 全員 | 共通ヘッダーに「管理者」「メンバー」などの表示名で示す |
| 自分の権限 | member/sub_user/obog 権限者 | 自分に付与されているロール |
| 全ロール編集 | admin 権限者 | カテゴリ別アコーディオン |

### Query パラメータ（Discord 送信結果フィードバック）
`RoleAccordion` の「保存してDiscordへ送信」が成功したとき、次のパラメータを付けて `/roles` をリロードする。
表示後は `history.replaceState` で URL からパラメータを削除するため、再読み込みしても同じメッセージは出ない。

| パラメータ | 値 | 意味 |
|-----------|-----|------|
| `pushed` | "1" | Push 完了 |
| `updated` | 数字 | 更新されたロール数 |
| `created` | 数字 | 新規作成ロール数 |
| `deleted` | 数字 | 削除ロール数 |
| `reordered` | 数字 | 並び順が変わったロール数（作成したロールは含めない） |
| `t` | 数字 | キャッシュ回避用のタイムスタンプ（表示には使わない） |

表示文言は「Discord に反映しました（更新 n 件・作成 n 件・削除 n 件・並び替え n 件）」とし、0 件の項目は省く。すべて 0 件の場合は「Discord に反映しました」のみ表示する。

### アクセス制御
| ユーザー状態 | 動作 |
|-----------|------|
| 未認証 | `/login?callbackUrl=%2Froles` へリダイレクト |
| 認証済みだが member/sub_user/obog/admin ではない | エラーメッセージ表示 |
| 権限を持たない場合 | エラーメッセージ表示 |
| member/sub_user/obog/admin | ページ表示、権限に応じた編集可能 |

## 操作

1. **ページロード時**
   - 認証チェック（Supabase + バックエンド）
   - ロール権限確認（`app_role`）
   - マニフェスト取得（バックエンド `/api/v1/manifest`）
   - Query パラメータから前回操作結果を解析して表示

2. **Member 権限（member/sub_user/obog）の場合**
   - 自分のロールのみ表示（`MemberSelfView` コンポーネント）
   - 自分へのロールの付与・解除が可能
   - セルフ付与できるカテゴリ（ゲーム・スキル等）に、権限なしのロールを新規作成できる（作成と同時に自分に付与）。ロールの編集・削除、カテゴリ操作はできない

3. **Admin 権限の場合**
   - 全ロール管理画面表示（`RoleAccordion` コンポーネント）
   - カテゴリ別にアコーディオン展開・折りたたみ
   - ロール追加・削除・並び替え可能

4. **同期操作**
   - 「保存してDiscordへ送信」クリック → DB 保存と Discord への反映を行い、成功するとページをリロードして結果をステータスバナーで表示

## 仕様API

### GET /api/v1/manifest
ロールマニフェスト取得

**レスポンス**
```json
{
  "categories": [
    { "id": "string", "name": "string", "color": "hex-color" }
  ],
  "roles": [
    {
      "id": "string",
      "name": "string",
      "category_id": "string",
      "position": number,
      "permissions": ["string"]
    }
  ]
}
```

### GET /api/v1/auth/me
ユーザー権限情報取得

**レスポンス**
```json
{
  "app_role": "member" | "sub_user" | "admin" | "obog" | "pre_member" | "none",
  "discord_id": "string",
  "display_name": "string",
  "avatar": "string"
}
```

## 関連DB

- `role_manifests` テーブル（ロールマニフェスト：ロール名、色、権限、位置、カテゴリ等）
- `role_categories` テーブル（ロール分類カテゴリ）
- `user_memberships` テーブル（ユーザーの権限・所属ロール）
- `v_users_with_app_role` VIEW（Supabase ユーザーと紐付けた動的 RBAC 判定）


## 備考

- Member 権限ユーザーは、バックエンドの権限チェックで自分のロールのみ表示するよう制限
- Admin 権限で Discord API へのロール操作を実行
- 同期タイムアウト設定あり（推定30秒〜1分）
- アバターは Discord CDN から取得（`https://cdn.discordapp.com/avatars/{discord_id}/{avatar_hash}.png`）

## 実装メモ

- `resolveUserInfoFromBackend()` で権限とユーザー情報を取得
- `fetchManifest()` は Server Action で実装
- Query パラメータは `page.tsx` の `parsePushResult()` で解析し（`pushed === "1"` の string 比較）、`RoleAccordion` の `pushResult` prop として渡す
- エラーメッセージは赤色パネルで表示（`siteStyles.ts` の `alertError`）
- `MemberSelfView` と `RoleAccordion` はコンポーネント分離で権限別UI を実装
