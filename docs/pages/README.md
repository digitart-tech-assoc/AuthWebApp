# 画面要件定義・サイトマップ (Pages)

フロントエンドが提供する各画面のルート構造と、対応する詳細要件定義書へのリンク一覧です。

---

## 1. サイトマップ・要件一覧

| ルート | 画面名・機能 | 対象ユーザー | 仕様書 |
| :--- | :--- | :--- | :--- |
| `/` | ルート（OAuth 転送 / `/join` へ転送） | 全員 | [index.md](./index.md) |
| `/login` | ログイン（Discord 認証） | 未ログイン | [login/index.md](./login/index.md) |
| `/contact` | お問い合わせフォーム | 全員 | [contact/index.md](./contact/index.md) |
| `/privacy` | プライバシーポリシー | 全員 | [privacy/index.md](./privacy/index.md) |
| `/non-member` | 対象外案内 | 入会対象外者 | [non-member/index.md](./non-member/index.md) |
| `/profile` | プロフィール確認・編集 | 認証済みメンバー | [profile/index.md](./profile/index.md) |
| `/sub-account` | サブアカウントの登録 | 招待リンクを受け取った人 | [sub-account/index.md](./sub-account/index.md) |
| `/roles` | ロール確認・マニフェスト管理 | メンバー / 管理者 | [roles/index.md](./roles/index.md)<br>・[一般メンバー表示](./roles/member-view.md)<br>・[管理者表示](./roles/admin-view.md) |
| `/members` | 会員管理・入会費照合 | 管理者 | [members/index.md](./members/index.md) |
| `/members/merge` | アカウントの統合 | 管理者 | [members/merge/index.md](./members/merge/index.md) |
| `/members/year-end` | 進級・卒業の確認 | 管理者 | [members/year-end/index.md](./members/year-end/index.md) |
| `/year-end` | 進級しない方の届け出 | メンバー | [year-end/index.md](./year-end/index.md) |
| `/join` | 入会案内トップ | 入会希望者 | [join/index.md](./join/index.md) |
| `/join/form` | 仮入会フォーム区分選択 | 入会希望者 | [join/form/index.md](./join/form/index.md) |
| `├─ /aoyama-student` | 青学在学生向け仮入会 | 在学生 | [join/form/aoyama-student/index.md](./join/form/aoyama-student/index.md) |
| `├─ /prospective-student` | 入学見込み向け仮入会 | 新入生・見込み生 | [join/form/prospective-student/index.md](./join/form/prospective-student/index.md) |
| `└─ /other` | 対象外向け案内 | その他 | [join/form/other/index.md](./join/form/other/index.md) |
| `/join/discord` | 「Discord で参加」の結果 | 仮入会の認証を終えた人 | [join/discord/index.md](./join/discord/index.md) |
| `/join/member` | 本入会申請フォーム（5ステップ） | 仮入会済みメンバー | [join/member/index.md](./join/member/index.md) |

---

## 2. ルーティング構造ツリー

```text
/
├─ / : コード付きアクセス時は /auth/callback へ、それ以外は /join へ転送する入口
├─ /login : Discord ログイン開始画面。認証失敗時の案内も表示
├─ /contact : 問い合わせフォーム。Discord チャンネルへの通知連携
├─ /privacy : プライバシーポリシー。個人情報の取扱いを掲載（認証不要）
├─ /non-member : 入会対象外向け案内ページ。問い合わせや仮入会へ誘導
├─ /profile : メンバー向けプロフィール編集ページ。未認証時はログインへ
├─ /sub-account : サブアカウントの招待リンクの行き先。招待した人を確認して登録
├─ /roles : ロール管理ページ。member は自分の権限、admin は編集画面
├─ /year-end : 留年・休学、退学・転出の届け出（会員。3 月の受付期間だけ）
├─ /members : 仮入会者一覧と入会費清算の管理ページ（管理者限定）
│   └─ /members/year-end : 進級・卒業の確認（管理者限定）
└─ /join : 入会案内の起点ページ。仮入会、本入会、問い合わせへ分岐
	├─ /join/form : 入会区分の選択ページ。在学生・入学見込み・その他を案内
	│  ├─ /join/form/aoyama-student : 在学生向け仮入会フォーム。学生番号からメール補完
	│  ├─ /join/form/prospective-student : 入学見込み向け仮入会フォーム。メール認証で申請
	│  └─ /join/form/other : 対象外向け案内ページ。条件説明と連絡先を表示
	├─ /join/discord : 仮入会の「Discord で参加」の結果。参加できなければ招待メールを案内
	└─ /join/member : 本入会フォーム。5 ステップで詳細情報と認証を進める
```
