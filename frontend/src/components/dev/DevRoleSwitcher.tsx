"use client";

/**
 * DevRoleSwitcher — 開発環境専用のロール切替モーダル
 *
 * 画面右下のフローティングボタンをクリックするとモーダルが開き、
 * 7つの権限（admin / member / pre_member / pre_member+paid / none / obog / sub_user）
 * をワンクリックで切り替えることができる。切り替わるのは見かけの権限だけで、DB は変わらない（#471）。
 * 「本入会を試す」だけは、自分の記録と Discord のロールを保存してから実際に変え、終わったら元に戻す。
 *
 * 既存のWebページに合わせた、白基調でシンプルなデザイン。
 * NODE_ENV === "development" の場合のみマウントされる（layout.tsx で制御）。
 */

import { useState, useSyncExternalStore } from "react";
import { trialErrorMessage } from "./trialMessages";

/* ─── 型定義 ─── */
type DevState = {
	discord_id: string | null;
	/** 見かけの権限と支払い状態 */
	current_role: string;
	is_paid: boolean;
	/** DB にある本来の権限と支払い状態 */
	real_role: string;
	real_is_paid: boolean;
	/** 見かけの権限に切り替えているか */
	overridden: boolean;
	/** 記録を保存して、本入会を試している間か */
	trial_active: boolean;
	available_roles: string[];
};

type Preset = {
	label: string;
	emoji: string;
	role: string;
	is_paid: boolean;
	description: string;
};

/* ─── プリセット ─── */
const PRESETS: Preset[] = [
	{
		label: "admin",
		emoji: "🔴",
		role: "admin",
		is_paid: false,
		description: "管理者権限。全機能・全管理画面にアクセス可能",
	},
	{
		label: "member",
		emoji: "🟢",
		role: "member",
		is_paid: false,
		description: "正会員。通常会員権限・ロール管理等にアクセス可能",
	},
	{
		label: "pre_member",
		emoji: "🟡",
		role: "pre_member",
		is_paid: false,
		description: "Discord参加済み・入会費未払い",
	},
	{
		label: "pre_member+paid",
		emoji: "🟠",
		role: "pre_member",
		is_paid: true,
		description: "Discord参加済み・入会費支払い完了者",
	},
	{
		label: "none",
		emoji: "⚪",
		role: "none",
		is_paid: false,
		description: "新規接触者。メンバーシップなし・未払い",
	},
	{
		label: "obog",
		emoji: "🔵",
		role: "obog",
		is_paid: false,
		description: "卒業生メンバー（OB/OG）",
	},
	{
		label: "sub_user",
		emoji: "🟣",
		role: "sub_user",
		is_paid: false,
		description: "サブユーザー（サブアカウント等）",
	},
];

/* ─── ロールごとの色（白背景用） ─── */
type RoleClasses = {
	/** フローティングボタンの枠 */
	trigger: string;
	/** 現在のロールのバッジ */
	badge: string;
	/** バッジの中の点 */
	dot: string;
	/** 一覧の中の、現在のロールの枠と背景 */
	current: string;
	/** 一覧の中の、現在のロールの文字 */
	text: string;
};

/** none と、対応表にないロールの色 */
const NEUTRAL_CLASSES: RoleClasses = {
	trigger: "border-slate-500",
	badge: "border-slate-200 bg-slate-50 text-slate-700",
	dot: "bg-slate-500",
	current: "border-slate-500 bg-slate-50",
	text: "text-slate-700",
};

const ROLE_CLASSES: Record<string, RoleClasses> = {
	admin: {
		trigger: "border-red-600",
		badge: "border-red-200 bg-red-50 text-red-700",
		dot: "bg-red-600",
		current: "border-red-600 bg-red-50",
		text: "text-red-700",
	},
	member: {
		trigger: "border-green-600",
		badge: "border-green-200 bg-green-50 text-green-700",
		dot: "bg-green-600",
		current: "border-green-600 bg-green-50",
		text: "text-green-700",
	},
	pre_member: {
		trigger: "border-amber-600",
		badge: "border-amber-200 bg-amber-50 text-amber-700",
		dot: "bg-amber-600",
		current: "border-amber-600 bg-amber-50",
		text: "text-amber-700",
	},
	obog: {
		trigger: "border-blue-600",
		badge: "border-blue-200 bg-blue-50 text-blue-700",
		dot: "bg-blue-600",
		current: "border-blue-600 bg-blue-50",
		text: "text-blue-700",
	},
	sub_user: {
		trigger: "border-violet-600",
		badge: "border-violet-200 bg-violet-50 text-violet-700",
		dot: "bg-violet-600",
		current: "border-violet-600 bg-violet-50",
		text: "text-violet-700",
	},
};

const roleClasses = (role: string | undefined): RoleClasses => (role && ROLE_CLASSES[role]) || NEUTRAL_CLASSES;

const focusRing = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2";

const subscribeNothing = () => () => {};

export default function DevRoleSwitcher() {
	// サーバーとハイドレーション時は false、その後は true（ブラウザでだけ表示する）
	const mounted = useSyncExternalStore(subscribeNothing, () => true, () => false);
	const [isOpen, setIsOpen] = useState(false);
	const [state, setState] = useState<DevState | null>(null);
	const [loading, setLoading] = useState(false);
	const [switching, setSwitching] = useState<string | null>(null);
	const [message, setMessage] = useState<string | null>(null);

	/* 現在の状態を取得 */
	const fetchState = async () => {
		try {
			setLoading(true);
			const res = await fetch("/api/dev/state");
			if (res.ok) {
				const data: DevState = await res.json();
				setState(data);
			}
		} catch {
			console.error("[DevRoleSwitcher] Failed to fetch state");
		} finally {
			setLoading(false);
		}
	};

	/* モーダルを開いたときに状態を取得 */
	const handleToggle = () => {
		if (!isOpen) fetchState();
		setIsOpen(!isOpen);
	};

	/* ロール切替 */
	const handleSwitch = async (preset: Pick<Preset, "role" | "is_paid">) => {
		const key = `${preset.role}-${preset.is_paid}`;
		setSwitching(key);
		setMessage(null);
		try {
			const res = await fetch("/api/dev/switch-role", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ role: preset.role, is_paid: preset.is_paid }),
			});
			if (res.ok) {
				const data = await res.json();
				setMessage(data.message);
				await fetchState();
				// 反映のためリロード
				setTimeout(() => {
					window.location.reload();
				}, 800);
			} else {
				// Backend のエラー文言は表示せず、HTTP ステータスだけを示す
				setMessage(`ロールの切り替えに失敗しました（HTTP ${res.status}）`);
			}
		} catch {
			setMessage("通信エラーが発生しました");
		} finally {
			setSwitching(null);
		}
	};

	/* 本入会を試し始める・元に戻す */
	const handleTrial = async (isPaid: boolean | null) => {
		const starting = isPaid !== null;
		if (starting && !window.confirm(
			"接続中の DB と Discord で、自分の会員種別・支払い・学生情報・ロールを実際に変えます。\n元の記録は保存し、「試すのを終えて元に戻す」で戻せます。始めますか？",
		)) return;
		setSwitching("trial");
		setMessage(null);
		try {
			const res = await fetch("/api/dev/trial", starting
				? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ is_paid: isPaid }) }
				: { method: "DELETE" });
			const data = (await res.json()) as { message?: string };
			if (res.ok) {
				setMessage(data.message ?? "完了しました");
				await fetchState();
				setTimeout(() => window.location.reload(), 1500);
			} else {
				setMessage(trialErrorMessage(res.status, data));
			}
		} catch {
			setMessage("通信エラーが発生しました");
		} finally {
			setSwitching(null);
		}
	};

	/* 現在のプリセットと一致するかチェック */
	const isCurrentPreset = (preset: Preset): boolean => {
		if (!state) return false;
		// 支払い状態で分かれているのは pre_member だけ
		return state.current_role === preset.role && (preset.role !== "pre_member" || state.is_paid === preset.is_paid);
	};

	const currentClasses = roleClasses(state?.current_role);

	if (!mounted) return null;

	return (
		<>
			{/* フローティングボタン */}
			<button
				id="dev-role-switcher-trigger"
				onClick={handleToggle}
				className={`fixed right-5 bottom-5 z-99999 flex size-12 cursor-pointer items-center justify-center rounded-full border-3 bg-slate-900/90 text-lg backdrop-blur-md text-white shadow-lg transition-colors ${focusRing} ${currentClasses.trigger}`}
				title="Dev Role Switcher"
			>
				🔑
			</button>

			{/* モーダル */}
			{isOpen && (
				<div className="fixed inset-0 z-99998 flex items-end justify-end p-5">
					{/* オーバーレイ */}
					<div className="absolute inset-0 bg-black/30 backdrop-blur-xs" onClick={() => setIsOpen(false)} />

					{/* モーダル本体（白基調・シンプル） */}
					<div id="dev-role-switcher-modal" className="relative mb-14 max-h-4/5 w-90 max-w-full overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 text-slate-900 shadow-xl">
						{/* ヘッダー */}
						<div className="mb-3.5 flex items-start justify-between border-b border-slate-200 pb-3">
							<div>
								<h3 className="text-base font-bold">🛠️ Dev Role Switcher</h3>
								<p className="mt-0.5 text-xs text-slate-500">開発環境専用 — 見かけの権限を切り替えます（切り替えでは DB は変わりません）</p>
								<p className="mt-0.5 text-xs text-amber-800">切り替えた後の保存・同期などの操作は、接続中の DB と Discord に実際に反映されます</p>
							</div>
							<button onClick={() => setIsOpen(false)} className={`flex size-10 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-sm text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 ${focusRing}`}>
								✕
							</button>
						</div>

						{/* 現在の状態 */}
						{state && (
							<div className="mb-3.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
								<div className="flex flex-wrap items-center gap-2 text-xs text-slate-700">
									<span>現在のロール:</span>
									<span
										className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 font-semibold ${currentClasses.badge}`}
									>
										<span className={`size-1.5 rounded-full ${currentClasses.dot}`} />
										{state.current_role}
									</span>
									{state.is_paid && <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-800">💰 支払済</span>}
								</div>
								{state.discord_id ? (
									<div className="mt-1.5 font-mono text-xs text-slate-500">Discord ID: {state.discord_id}</div>
								) : (
									<div className="mt-1.5 text-xs text-amber-800">
										⚠️ 未ログイン（ロール切替にはDiscordログインが必要です）
									</div>
								)}
								{state.overridden && (
									<button
										id="dev-switch-reset"
										onClick={() => handleSwitch({ role: state.real_role, is_paid: state.real_is_paid })}
										disabled={switching !== null}
										className={`mt-2.5 w-full cursor-pointer rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-100 disabled:opacity-60 ${focusRing}`}
									>
										本来の権限（{state.real_role}）に戻す
									</button>
								)}
							</div>
						)}

						{loading && !state && (
							<div className="p-4 text-center text-sm text-slate-500">読み込み中...</div>
						)}

						{/* プリセット一覧 */}
						<div className="flex flex-col gap-1.5">
							{PRESETS.map((preset) => {
								const key = `${preset.role}-${preset.is_paid}`;
								const isCurrent = isCurrentPreset(preset);
								const isLoading = switching === key;
								const classes = roleClasses(preset.role);

								return (
									<button
										key={key}
										id={`dev-switch-${preset.role}${preset.is_paid ? "-paid" : ""}`}
										onClick={() => handleSwitch(preset)}
										disabled={isLoading || isCurrent}
										className={`flex w-full items-center gap-2.5 rounded-lg border px-3 py-2.5 text-left text-slate-900 transition-colors ${focusRing} ${
											isCurrent
												? `cursor-default ${classes.current}`
												: "cursor-pointer border-slate-200 bg-white not-disabled:hover:border-slate-300 not-disabled:hover:bg-slate-50"
										} ${isLoading ? "opacity-60" : ""}`}
									>
										<span className="shrink-0 text-base">{preset.emoji}</span>
										<div className="min-w-0 flex-1">
											<div className="flex items-center gap-1.5 text-sm font-semibold">
												<span className={isCurrent ? classes.text : undefined}>
													{preset.label}
												</span>
												{isCurrent && (
													<span className={`text-xs font-semibold ${classes.text}`}>
														✓ 現在
													</span>
												)}
											</div>
											<div className="mt-0.5 text-xs text-slate-500">{preset.description}</div>
										</div>
										{isLoading && <span className="text-xs">⏳</span>}
									</button>
								);
							})}
						</div>

						{/* 本入会を試す */}
						{state?.discord_id && (
							<div className={`mt-3.5 rounded-lg border px-3 py-2.5 text-xs ${state.trial_active ? "border-amber-600 bg-amber-50" : "border-slate-200"}`}>
								<p className="text-sm font-semibold">本入会を試す{state.trial_active && "（試しています）"}</p>
								<p className="mt-0.5 text-slate-500">
									{state.trial_active
										? "元の記録は保存済みです。終わったら必ず元に戻してください"
										: "自分の記録を保存して仮会員になり、登録とロールの付与を実際に試します。DB と Discord が変わります"}
								</p>
								<div className="mt-2 flex gap-2">
									{(state.trial_active
										? [{ id: "finish", label: "試すのを終えて元に戻す", value: null }]
										: [{ id: "paid", label: "支払い済みで始める", value: true }, { id: "unpaid", label: "未払いで始める", value: false }]
									).map(({ id, label, value }) => (
										<button
											key={id}
											id={`dev-trial-${id}`}
											onClick={() => handleTrial(value)}
											disabled={switching !== null}
											className={`flex-1 cursor-pointer rounded-lg border border-slate-300 bg-white px-2 py-2 font-semibold text-slate-700 transition-colors hover:bg-slate-100 disabled:opacity-60 ${focusRing}`}
										>
											{switching === "trial" ? "処理中..." : label}
										</button>
									))}
								</div>
							</div>
						)}

						{/* 通知メッセージ */}
						{message && (
							<div
								className={`mt-3 rounded-lg border px-3 py-2.5 text-xs leading-normal ${
									message.startsWith("エラー") || message.startsWith("通信エラー")
										? "border-red-200 bg-red-50 text-red-700"
										: "border-emerald-200 bg-emerald-50 text-emerald-700"
								}`}
							>
								{message}
							</div>
						)}

						{/* フッター */}
						<div className="mt-3.5 border-t border-slate-200 pt-2.5 text-center text-xs text-slate-500">
							このツールは開発環境でのみ表示されます
						</div>
					</div>
				</div>
			)}
		</>
	);
}
