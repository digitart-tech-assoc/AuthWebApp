## 概要

メンバー管理ページ（`/members`）は、仮入会者（Pre-Member）の一覧表示と入会費清算管理ページです。Discord 名・Discord ID での検索と、入会費の状態での絞り込みができ、管理者が仮入会者の入会費支払いを追跡・記録します。本ページは admin 権限推定で、入会処理に関連したデータ管理を行います。

## 主要要件

- 仮入会者（Pre-Member）リストの表示
- 仮入会・支払済み・未払いの人数の表示
- Discord 名・Discord ID による検索と、入会費の状態による絞り込み
- 入会費支払い状態の管理
- 入会費清算記録機能
- モーダルダイアログで詳細操作

## 非機能要件

- クライアントコンポーネント（React フック使用）
- 非同期データフェッチ（useEffect / useCallback）
- 検索・絞り込み・ページ送りは、読み込んだ一覧に対して画面の中で行う
- ローディング・エラーハンドリング

## 画面構成

UI 刷新済みの画面です（[UI 設計方針](../../frontend/ui-design-policy.md)）。ルートの旧ヘッダーは表示せず、`members/layout.tsx` が管理者であることを確かめたうえで、共通の枠（`components/site/SiteShell.tsx`）を表示します。

| 領域 | 内容 |
|-----|------|
| ヘッダー・フッター | 刷新済み画面の共通部品。会員向けのナビの現在地は「メンバー管理」 |
| 注意の帯 | 個人情報を含む画面であることと、画面共有・スクリーンショットへの注意（橙） |
| ページ見出し | 見出し「メンバー管理」と説明文 |
| 人数 | 仮入会・入会費 支払済み・入会費 未払いの人数。検索や絞り込みをしても、全体の人数のまま変わらない |
| 検索・絞り込み | Discord 名・Discord ID の検索欄と、入会費（すべて・未払い・支払済み）の選択欄。入力するとすぐに反映する |
| 一覧 | 仮入会者の表（列: メンバー・Discord ID・仮入会日・入会費・操作）。仮入会日の新しい順に並べる。メンバーの列は Discord ユーザー名と、異なる場合は表示名を添える。Discord ID と仮入会日は等幅フォントで、仮入会日は日付だけを出す（日時はマウスを重ねると表示）。支払い状態は緑の「支払済み」、橙の「未払い」のバッジで示し、行は薄くしない。画面幅 `md`（768px）未満では Discord ID、`sm`（640px）未満では仮入会日の列を省き、ボタンの文言を「記録」に縮める |
| ページ送り | 表示中の件数と「前へ」「次へ」。1 ページは 20 件 |
| 入会費清算のモーダル（`components/site/ModalFrame.tsx`） | 対象のメンバー、結果の表示、メモ、「キャンセル」（副ボタン）、「入会費清算」（主ボタン）。枠の外を押しても閉じない |

画面写真は [メンバー管理](../../manuals/members-admin.md#2-画面の見方) を参照。

## 必要項目・操作

### Pre-Member 表示情報
| 項目 | 型 | 説明 |
|-----|-----|------|
| Discord ユーザー名 | string | Discord の username |
| Discord 表示名 | string | Discord の display_name（異なる場合は別表示） |
| Discord ID | string | 一意識別子 |
| 仮入会日 | timestamp | 仮入会した日時 |
| 支払い状態 | boolean | `is_paid` フラグ |

API は `supabase_user_id`・`user_id` も返すが、管理者が判断に使わないため一覧には表示しない。氏名・学生番号・区分・本入会の状態は API が返さないため、表示していない。

### 操作ボタン
| ボタン | 条件 | 動作 |
|--------|------|------|
| 支払いを記録 | `is_paid === false` | モーダル開く |

支払済み（`is_paid === true`）の行にはボタンを出さず、「支払済み」のバッジだけを表示する。

## 操作

1. **ページロード時**
   - 全 Pre-Member リスト取得
   - ローディング表示中

2. **検索・絞り込み**
   - 検索欄への入力、または入会費の選択
   - 読み込み済みの一覧を `filterMembers()` で絞り込み、1 ページ目を表示（API は呼ばない）

3. **「前へ」「次へ」ボタン クリック**
   - 一覧のページを切り替え

4. **「支払いを記録」ボタン クリック（支払い未済のメンバー）**
   - モーダルダイアログ表示
   - メンバー情報を表示
   - メモ入力フィールド表示

5. **入会費清算ボタン クリック**
   - メモを送信
   - `registerPaidInvitation()` 実行
   - 成功メッセージ表示 → 1秒後モーダル自動閉じ
   - リスト再読み込み

6. **キャンセルボタン クリック**
   - モーダルを閉じる
   - 入力状態もリセット

## 仕様API

### Server Action: getPreMemberList
**ファイル**: `/frontend/src/actions/members.ts`

```typescript
async function getPreMemberList(query?: string): Promise<PreMember[]>
```

**パラメータ**
- `query`（オプション）: Discord ID で絞り込み（この画面では使わず、常に全件を取得する）

**レスポンス**
```typescript
interface PreMember {
  discord_id: string;
  discord_username: string;
  discord_display_name?: string;
  supabase_user_id?: string;
  user_id?: string;
  assigned_at?: string; // ISO 8601 datetime
  is_paid: boolean;
}
```

### Server Action: registerPaidInvitation
**ファイル**: `/frontend/src/actions/members.ts`

```typescript
async function registerPaidInvitation(
  discord_id: string,
  note?: string
): Promise<{ ok: boolean }>
```

**パラメータ**
- `discord_id`: 対象メンバーのDiscord ID
- `note`（オプション）: 清算に関するメモ（例：「銀行振込済み」）

**レスポンス**
```json
{ "ok": true | false }
```

## 関連DB

- `user_memberships` テーブル（`role = 'pre_member'` の仮入会者レコード）
- `paid_invitations` テーブル（入会費清算・照合記録）


## 備考

- 本ページは admin 権限推定（アクセス制御は middleware で実施）
- 支払い済みメンバーには「支払いを記録」ボタンを表示しない
- 検索欄が空で、入会費が「すべて」の場合は全件を表示
- モーダルのメモ入力は入会費の支払い方法などを記録するためのフリーテキスト

## 実装メモ

- `useState` で members, loading, error, selectedMember, noteInput などを管理
- 並び順・絞り込み・ページ送りの計算は `members/_components/memberList.ts` にまとめ、同じ階層の `memberList.test.mjs` でテストする
- `useCallback` で `loadMembers` 関数をメモ化（依存関係管理）
- `useEffect` で マウント時に自動的に `loadMembers()` 呼び出し
- エラーメッセージは赤色パネル表示（`siteStyles.ts` の `alertError`、`role="alert"`）。清算の失敗は、モーダルを開いているあいだはモーダルの中に表示する
- 成功メッセージは緑色パネル表示（`siteStyles.ts` の `alertVerified`、`role="status"`）
- モーダルは `role="dialog"`・`aria-modal`・`aria-labelledby` を持ち、メモのラベルは入力欄と関連付ける
