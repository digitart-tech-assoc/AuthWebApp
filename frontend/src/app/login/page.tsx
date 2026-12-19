// 役割: ログイン (/login)

import type { Metadata } from "next";
import { CircleAlert, Hash, Image, Mail, UserRound } from "lucide-react";
import DiscordMark from "@/components/site/DiscordMark";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { alertError, btnDiscord, panel, panelTitle } from "@/components/site/siteStyles";

export const metadata: Metadata = {
	title: "ログイン | Digitart サークル認証システム",
};

// Discord の認可画面に進む前に、何を受け取るかを示す。
// Supabase の Discord 連携は既定のスコープ（identify・email）だけを要求しており、
// プライバシーポリシーの「Discord 連携および会員管理を通じて取得する情報」とそろえている
const RECEIVED_INFO = [
	{ icon: UserRound, label: "ユーザー名・表示名" },
	{ icon: Image, label: "アイコン（アバター画像）" },
	{ icon: Mail, label: "メールアドレス" },
	{ icon: Hash, label: "ユーザー ID" },
] as const;

type LoginPageProps = {
	searchParams?:
		| { callbackUrl?: string; error?: string }
		| Promise<{ callbackUrl?: string; error?: string }>;
};

export default async function LoginPage({ searchParams }: LoginPageProps) {
	const params = await Promise.resolve(searchParams);
	const callbackUrl = params?.callbackUrl ?? "/roles";
	const error = params?.error;
	const errorMessage =
		error === "auth_callback_error"
			? "認証に失敗しました。もう一度お試しください。"
			: error === "discord_email_required"
				? "Discord アカウントにメールアドレスが登録されていないため、ログインできません。Discord 側でメールアドレスを登録してから再度お試しください。"
				: error
					? "エラーが発生しました。"
					: null;

	return (
		<main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
			<div className="flex flex-col gap-2.5">
				<h1 className="text-3xl leading-snug font-bold">ログイン</h1>
				<p className="text-body text-slate-700">Discord アカウントでログインしてください。</p>
			</div>

			<div className={`${panel} grid gap-8 lg:grid-cols-2 lg:gap-0 lg:divide-x lg:divide-slate-200`}>
				<section className="flex min-w-0 flex-col gap-5.5 lg:pr-8" aria-labelledby="login-discord">
					<div className="flex flex-col gap-2">
						<h2 id="login-discord" className={panelTitle}>
							Discord でログイン
						</h2>
						<p className="text-sm leading-relaxed text-slate-700">
							ボタンを押すと Discord の認可画面に移動します。内容を確認して「認証」を押すと、このサイトに戻ってログインが完了します。
						</p>
					</div>
					{errorMessage && (
						<div role="alert" className={alertError}>
							<CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
							{errorMessage}
						</div>
					)}
					<div className="flex flex-col gap-3">
						<a
							href={`/auth/login/discord?callbackUrl=${encodeURIComponent(callbackUrl)}`}
							className={`${btnDiscord} w-full`}
						>
							<DiscordMark className="size-5 shrink-0" />
							Discord でログイン
						</a>
						<PrivacyConsentNotice action="ログイン" />
					</div>
				</section>

				<section
					className="flex min-w-0 flex-col gap-4 border-t border-slate-200 pt-8 lg:border-t-0 lg:pt-0 lg:pl-8"
					aria-labelledby="login-received-info"
				>
					<div className="flex flex-col gap-2">
						<h2 id="login-received-info" className="text-sm font-bold">
							Discord から受け取る情報
						</h2>
						<p className="text-sm leading-relaxed text-slate-700">
							本人確認と会員情報の表示のため、次の情報だけを受け取ります。
						</p>
					</div>
					<ul className="grid gap-2 sm:grid-cols-2">
						{RECEIVED_INFO.map(({ icon: Icon, label }) => (
							<li
								key={label}
								className="flex items-center gap-2.5 rounded-md border border-slate-200 px-3.5 py-3 text-sm text-slate-900"
							>
								<Icon className="size-4 shrink-0 text-slate-600" aria-hidden="true" />
								{label}
							</li>
						))}
					</ul>
					<p className="text-sm leading-relaxed text-slate-600">
						Discord のパスワードや、メッセージの内容を受け取ることはありません。
					</p>
				</section>
			</div>
		</main>
	);
}
