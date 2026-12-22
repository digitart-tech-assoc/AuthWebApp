// VPS が止まっていても表示できるよう、外部の CSS・画像・フォントは読み込まない。
// 計画メンテナンス以外の障害でも表示されるため、原因や復旧時刻は断定しない。
export function renderUnavailablePage() {
	return `<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ただいまご利用いただけません | Digitart</title>
<style>
	* { box-sizing: border-box; }
	body {
		margin: 0;
		min-height: 100vh;
		display: grid;
		place-items: center;
		padding: 24px;
		background: #f4f5f7;
		color: #1a1d23;
		font-family: -apple-system, BlinkMacSystemFont, "Hiragino Sans", "Noto Sans JP", "Yu Gothic", Meiryo, sans-serif;
		line-height: 1.8;
	}
	main {
		width: 100%;
		max-width: 520px;
		padding: 32px;
		background: #fff;
		border: 1px solid #e2e8f0;
		border-top: 4px solid #8cc63f;
		border-radius: 8px;
	}
	h1 { margin: 0 0 16px; color: #141414; font-size: 1.375rem; line-height: 1.5; }
	p { margin: 0 0 12px; font-size: 0.9375rem; }
	.actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
	a { padding: 8px 16px; border: 1px solid #141414; border-radius: 6px; color: #141414; font-size: 0.9375rem; font-weight: 600; text-decoration: none; }
	a.primary { background: #141414; color: #fff; }
	a:focus-visible { outline: 3px solid #8cc63f; outline-offset: 2px; }
</style>
</head>
<body>
<main>
	<h1>ただいまご利用いただけません</h1>
	<p>サーバーのメンテナンス、または一時的な不具合により、ページを表示できません。</p>
	<p>ご不便をおかけしますが、しばらく時間をおいてから、もう一度お試しください。</p>
	<div class="actions">
		<a class="primary" href="">再読み込み</a>
		<a href="https://www.digitart.jp/">Digitart 公式サイト</a>
	</div>
</main>
</body>
</html>
`;
}
