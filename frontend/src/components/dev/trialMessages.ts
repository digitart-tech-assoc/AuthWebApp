// 役割: 開発用の「本入会を試す」が失敗したときの文言（Backend の文言は使わず、code から決める）

const TRIAL_ERROR_MESSAGES: Record<string, string> = {
	not_migrated: "接続先の DB に、マイグレーション 0027_dev_trial_snapshots が適用されていません。",
	already_started: "すでに試しています。元に戻してから始めてください。",
	sub_account: "サブアカウントと、使わなくなったアカウントでは試せません。",
	has_sub_accounts: "サブアカウントを持つアカウントでは試せません。サブアカウントの権限とロールが変わり、元に戻せなくなるためです。",
	not_started: "試していません。画面を再読み込みしてください。",
	restore_mismatch: "保存した記録と一致しなかったため、何も変えずに中止しました。記録は保存したままです。",
	discord_not_configured: "DISCORD_TOKEN と DISCORD_GUILD_ID が設定されていません。",
	not_in_server: "Discord のサーバーに参加していません。参加してからやり直してください。",
	guild_changed: "試し始めたときと DISCORD_GUILD_ID が違います。元の設定に戻してからやり直してください。",
	discord_failed: "Discord と通信できなかったため、何も変えていません。時間をおいてやり直してください。",
	discord_restore_failed: "Discord のロールを戻せませんでした。記録は保存したままです。時間をおいてやり直してください。",
};

/** Backend の応答（{ detail: { code } }）から、画面に出す文言を決める。知らない code は HTTP ステータスだけを示す */
export function trialErrorMessage(status: number, body: unknown): string {
	const code = (body as { detail?: { code?: unknown } } | null)?.detail?.code;
	const known = typeof code === "string" && Object.hasOwn(TRIAL_ERROR_MESSAGES, code);
	return `エラー: ${known ? TRIAL_ERROR_MESSAGES[code] : `失敗しました（HTTP ${status}）`}`;
}
