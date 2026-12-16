## 概要

プライバシーポリシーページ（`/privacy`）は、Digitart テクノロジー愛好会が運営する本サービスおよび連携 Discord Bot における個人情報の取扱いを公表するページです。未ログインでも誰でも閲覧できます。

## 主要要件

- プライバシーポリシー本文（第1条〜第12条）の表示
- 目次サイドバーからの各条文へのページ内アンカー遷移
- 関連ページ（`/contact`、`/profile`）および公式メールアドレス（`aoyama.tech.exe@gmail.com`）へのリンク
- 認証不要での公開（未ログイン時でも閲覧可能）

## 非機能要件

- サーバーコンポーネント（静的テキスト中心の高速レンダリング）
- レスポンシブデザイン（Tailwind CSS）

## 画面構成

UI 刷新済みの画面です（[UI 設計方針](../../frontend/ui-design-policy.md)）。ルートの旧ヘッダーは表示せず、`privacy/layout.tsx` が共通の枠（`components/site/SiteShell.tsx`）を表示します。

| 領域 | 内容 |
|-----|------|
| ヘッダー・フッター | 刷新済み画面の共通部品（`SiteHeader` / `SiteFooter`）。フッターには `/privacy` へのリンクを設置 |
| ページ見出し | ラベル（`PRIVACY POLICY`）、見出し「プライバシーポリシー」、前文、大学の公式システムではない旨の注記 |
| 本文パネル | 第1条（取得する情報）〜第12条（お問い合わせ窓口）の条文。各セクションにアンカー ID（`#article-1`〜`#article-12`）を付与 |
| 補足欄（デスクトップ時は右側に追従表示） | 目次（第1条〜第12条へのページ内リンク）とお問い合わせフォーム（`/contact`）への案内 |

画面幅 `lg`（1024px）以上では本文パネルと補足欄を横に並べ、それ未満では縦に積む。

## 仕様API

利用API：なし

## 関連DB

なし

## 備考

- `frontend/src/middleware.ts` の保護対象パスに含めないため、未ログイン状態でも閲覧可能。
- 各フォーム（`/contact`、`/join/form/aoyama-student`、`/join/form/prospective-student`、`/join/member`、`/profile`）および `/login` の同意文面（`components/site/PrivacyConsentNotice.tsx`）からは、入力中の内容を失わないよう別タブ（`target="_blank" rel="noopener noreferrer"`）で開く。
- 制定日は明記しない運用としている。
