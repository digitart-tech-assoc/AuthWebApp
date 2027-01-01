## 概要

会員管理・入会費照合ページ（`/members`）は、対面で受け取った入会費を記録する受付画面です。仮入会者（Pre-Member）と今年度に本入会を終えた人の一覧表示と、入会費清算管理ページです。学生番号・氏名・Discord 名での検索と、入会費・区分・本入会の状態での絞り込みができ、管理者が仮入会者の入会費支払いを追跡・記録します。本ページは admin 権限推定で、入会処理に関連したデータ管理を行います。

## 主要要件

- 仮入会者（Pre-Member）と、今年度に本入会を終えた人のリストの表示
- 仮入会・支払済み・本入会完了・未払いの人数の表示
- 学生番号・氏名・Discord 名で支払う人を探す受付
- 一覧の、入会費・区分・本入会の状態による絞り込み
- 一覧の CSV の書き出し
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
| ヘッダー・フッター | 刷新済み画面の共通部品。会員向けのナビの現在地は「会員管理」 |
| 注意の帯 | 個人情報を含む画面であることと、画面共有・スクリーンショットへの注意（橙） |
| ページ見出し | 見出し「会員管理・入会費照合」、年度（4 月始まり・日本時間の今日の日付から計算）と説明文、「アカウントの統合」（[/members/merge](./merge/index.md) を開く）、「進級・卒業の確認」（[/members/year-end](./year-end/index.md) を開く）、「CSV を書き出す」（すべて副ボタン） |
| 退学・転出の届け出のお知らせ（`PendingLeaves.tsx`） | 届け出た人が会員のまま残っているときだけ、年度ごとの件数を橙で示し、[/members/year-end](./year-end/index.md) の退学・転出の一覧へリンクする（#357） |
| 入会費の受付（`ReceptionSearch.tsx`） | 学生番号・氏名・Discord 名（表示名・ユーザー名）の検索欄。入力するとすぐに、結果をカードで表示する。カードには氏名・学生番号・Discord 名・区分・支払い状態と「支払いを記録」（支払済みの人と本入会を終えた人は「詳細」）を出す。本入会を終えた人には支払い状態を出さない。未払いの人を先に並べ、6 件まで表示する。全角と半角、大文字と小文字、空白の有無は区別しない。申請と結び付いていない人は Discord 名で表示する |
| 人数 | 仮入会・入会費 支払済み・本入会 完了・入会費 未払い（橙の数字）の人数。仮入会・支払済み・未払いは、本入会を終えていない人だけを数える。本入会 完了は、今年度に会員種別が `member` になった人数。絞り込みをしても変わらない。画面幅 `lg`（1024px）未満では 2 列にする |
| 絞り込み | 一覧の入会費（すべて・未払い・支払済み）・区分（すべて・在学生・入学見込み・不明）・本入会（すべて・未申請・完了）の選択欄。選ぶとすぐに反映し、行の選択は解除する。入会費の「未払い」「支払済み」には、人数と合わせるため、本入会を終えた人を含めない |
| 一覧 | 仮入会者と今年度の入会者の表（列: 選択・氏名と Discord 名・学生番号・区分・仮入会日・入会費・本入会・操作）。仮入会日（本入会を終えた人は本入会日）の新しい順に並べる。1 行目に氏名、2 行目に Discord 名を出し、氏名が分からない人は Discord 名だけを出す。Discord 名は表示名を優先し、なければユーザー名を出す。支払い状態は「支払済み」（緑）・「未払い」（無彩色）のバッジで示し、本入会を終えた人は支払いの記録の有無によらず「—」にする（#422）。画面幅 `lg`（1024px）未満では区分と仮入会日、`md`（768px）未満では本入会、`sm`（640px）未満では学生番号の列を省き、「支払いを記録」を「記録」に縮める |
| ページ送り | 表示中の件数・選択中の件数と「前へ」「次へ」。1 ページは 20 件 |
| 会員の詳細のモーダル | 支払済みの人と本入会を終えた人の氏名・学生番号・区分・Discord 名・ユーザー名・Discord ID・仮入会日（本入会を終えた人は本入会日）・入会費・本入会、支払いの履歴（記録と取り消しの日時・管理者・メモ・理由）と「閉じる」。その支払いを記録した管理者には、本入会が済むまで「記録を取り消す」を出す（`PaidMemberModal.tsx`） |
| 記録を取り消すモーダル | 取り消すとどうなるかの説明、対象のメンバー、取り消しの理由（必須・500 文字まで）、「戻る」（副ボタン）、「記録を取り消す」（赤枠）。枠の外を押しても閉じない |
| 支払いを記録するモーダル（`components/site/ModalFrame.tsx`） | 本人であることの確認の案内、対象のメンバー（詳細のモーダルと同じ項目）、結果の表示、支払いの履歴（取り消した後に記録し直すときだけ）、メモ、「キャンセル」（副ボタン）、「支払いを記録する」（主ボタン）。枠の外を押しても閉じない |

画面写真は [会員管理](../../manuals/members-admin.md#2-画面の見方) を参照。

## 必要項目・操作

### Pre-Member 表示情報
| 項目 | 型 | 説明 |
|-----|-----|------|
| Discord ユーザー名 | string | Discord の username |
| Discord 表示名 | string | サーバーでのニックネーム。なければ Discord の表示名、それもなければユーザー名。一覧の「Discord 名」に優先して使う |
| Discord ID | string | 一意識別子。一覧には出さず、モーダルにだけ表示する |
| 氏名 | string \| null | 結び付いた申請の氏名。本入会を終えた人は、プロフィールの氏名を優先する。どちらもない人は `null` |
| 学生番号 | string \| null | 在学生向けフォームの申請から求める。本入会を終えた人は、プロフィールの学生番号を優先する |
| 区分 | string \| null | 申請のフォームの種類（在学生・入学見込み） |
| 仮入会日 | timestamp \| null | 仮入会した日時。本入会を終えた人は `null` |
| 本入会 | string | `not_applied`（未申請）・`completed`（完了） |
| 支払い状態 | boolean | `is_paid` フラグ |

API は `supabase_user_id`・`user_id` も返すが、管理者が判断に使わないため一覧には表示しない。申請との結び付きは「Discord で参加」で作る（#347）。招待リンクから参加した人は結び付かないため、本入会でプロフィールを登録するまで氏名と学生番号は出ない。

### 操作ボタン
| ボタン | 条件 | 動作 |
|--------|------|------|
| 支払いを記録 | 本入会を終えておらず、`is_paid === false` | 支払いを記録するモーダルを開く |
| 詳細 | `is_paid === true`、または本入会を終えた人 | 会員の詳細のモーダルを開く |
| 記録を取り消す | 支払いを記録した本人で、本入会が済んでいない | 理由を入力して、支払いの記録を取り消す |
| CSV を書き出す | 対象が 1 件以上 | 選択した人（選択がなければ、絞り込んだ一覧のすべて）の氏名・学生番号・区分・Discord 名・仮入会日・入会費・本入会を CSV で保存する |

CSV は画面の中で作り、サーバーには送らない。Excel 向けに BOM を付け、`=` などで始まる値は数式にならないよう先頭に `'` を付ける。

## 操作

1. **ページロード時**
   - 仮入会者と今年度の入会者のリストを取得（`include_joined=true`）
   - ローディング表示中

2. **支払う人の検索**
   - 検索欄に入力すると、読み込み済みの一覧から `searchMembers()` で探してカードを表示（API は呼ばない）。下の一覧には影響しない

3. **一覧の絞り込み**
   - 入会費・区分・本入会の選択
   - 読み込み済みの一覧を `filterMembers()` で絞り込み、1 ページ目を表示（API は呼ばない）

4. **「前へ」「次へ」ボタン クリック**
   - 一覧のページを切り替え

5. **「支払いを記録」ボタン クリック（支払い未済のメンバー）**
   - モーダルダイアログ表示
   - メンバー情報を表示
   - メモ入力フィールド表示

6. **「支払いを記録する」ボタン クリック**
   - メモを送信
   - `registerPaidInvitation()` 実行
   - 成功メッセージ表示 → 1秒後モーダル自動閉じ
   - 成功したら `loadMembers()` でリスト再読み込み（失敗したときは読み込み直さない）。モーダルが閉じるのを待たずに始める
   - 検索・絞り込みの条件とページ番号は残す。ページ数が減って範囲外になったときは、最後のページを表示する
   - 読み込み直した一覧で絞り込みから外れた人は、選択中の件数と CSV の対象に含めない。選んだ人が全員外れたときは「0 件を選択中」とし、CSV は書き出せない（絞り込んだ全員の書き出しには切り替えない）。検索・絞り込みを変えると選択は解除される
   - 再読み込みに失敗したときは、清算の成功メッセージとは別に、一覧の取得エラーを画面に表示する（一覧は前の内容のまま）

7. **キャンセルボタン クリック**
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
  name: string | null;
  student_number: string | null;
  form_type: string | null;
  join_status: "not_applied" | "completed";
  joined_at: string | null;
}
```

### Server Action: registerPaidInvitation
**ファイル**: `/frontend/src/actions/members.ts`

```typescript
async function registerPaidInvitation(
  discord_id: string,
  note?: string
): Promise<{ ok: true } | { ok: false; code: string | null }>
```

**パラメータ**
- `discord_id`: 対象メンバーのDiscord ID
- `note`（オプション）: 清算に関するメモ（例：「銀行振込済み」）

`code` が `already_recorded` のとき（ほかの管理者が先に記録していたとき）は、一覧も読み込み直す。

### Server Action: cancelPaidInvitation / getPaymentHistory
**ファイル**: `/frontend/src/actions/members.ts`

```typescript
async function cancelPaidInvitation(discordId: string, reason: string): Promise<{ ok: true } | { ok: false; code: string | null }>
async function getPaymentHistory(discordId: string): Promise<{ can_cancel: boolean; history: PaymentHistoryItem[] } | null>
```

履歴は、詳細または支払いを記録するモーダルを開いたときに読み込む。取り消せるかどうかは Backend が判定する（[API 仕様](../../api/v1/members.md)）。エラーの文言は `paymentMessages.ts` で `code` から決める。

## 関連DB

- `user_memberships` テーブル（`pre_member` の行と、今年度の `member` の行）
- `join_requests` テーブル（結び付いた申請の氏名・メールアドレス・区分）
- `student_profiles` テーブル（本入会を終えた人の氏名・学生番号）
- `payments` テーブル（入会費の支払いの記録と取り消しの履歴）
- `discord_accounts` テーブル（Discord ID から、支払いを持つ人を求める）
- `role_audit_logs` テーブル（支払いの記録と取り消しの監査ログ）


## 備考

- 本ページは admin 権限推定（アクセス制御は middleware で実施）
- 支払い済みメンバーには「支払いを記録」の代わりに「詳細」を表示する
- 選択欄がすべて「すべて」の場合は全件を表示
- メモと取り消しの理由の入力欄には、個人情報を書かないよう注意書きを出す。内容はログ・エラーに出さない
- まとめて記録する機能は、対面で都度記録するため設けていない
- モーダルのメモ入力は入会費の支払い方法などを記録するためのフリーテキスト

## 実装メモ

- `useState` で members, loading, error, selectedMember, noteInput などを管理
- 並び順・検索・絞り込み・ページ送り・CSV の処理は `members/_components/memberList.ts` にまとめ、同じ階層の `memberList.test.mjs` でテストする
- 清算と一覧の再読み込みの順序は `members/_components/settlePayment.ts` にまとめ、`settlePayment.test.mjs` でテストする
- `useCallback` で `loadMembers` 関数をメモ化（依存関係管理）
- `useEffect` で マウント時に自動的に `loadMembers()` 呼び出し
- エラーメッセージは赤色パネル表示（`siteStyles.ts` の `alertError`、`role="alert"`）。清算の失敗は、モーダルを開いているあいだはモーダルの中に表示する
- 成功メッセージは緑色パネル表示（`siteStyles.ts` の `alertVerified`、`role="status"`）
- モーダルは `role="dialog"`・`aria-modal`・`aria-labelledby` を持ち、メモのラベルは入力欄と関連付ける
