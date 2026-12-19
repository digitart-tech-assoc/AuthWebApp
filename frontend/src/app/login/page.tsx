// 役割: ログイン (/login)

import type { Metadata } from "next";
import Link from "next/link";
import { Check, CircleAlert, Lock, X } from "lucide-react";
import DiscordMark from "@/components/site/DiscordMark";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { alertError, btnDiscord, textLink } from "@/components/site/siteStyles";

export const metadata: Metadata = {
	title: "会員ログイン | Digitart サークル認証システム",
};

// Discord の認可画面に進む前に、何を受け取るかを示す。
// Supabase の Discord 連携は既定のスコープ（identify・email）だけを要求しており、
// プライバシーポリシーの「Discord 連携および会員管理を通じて取得する情報」とそろえている
const RECEIVED_INFO = ["ユーザー名・アイコン・ユーザー ID", "メールアドレス"] as const;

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
		<main className="mx-auto flex w-full max-w-6xl flex-col items-center gap-4 px-6 pt-12 pb-18 sm:pt-18">
			<div className="w-full max-w-lg rounded-lg border border-slate-200 bg-white">
				<div className="flex flex-col gap-2 border-b border-slate-200 p-6 sm:p-8">
					<p className="flex items-center gap-2 font-mono text-xs font-medium text-slate-600">
						<span className="size-2 shrink-0 bg-signal" aria-hidden="true" />
						SIGN IN
					</p>
					<h1 className="text-3xl leading-snug font-bold">会員ログイン</h1>
					<p className="text-body text-slate-700">
						Digitart の Discord サーバーに参加しているアカウントでログインします。
					</p>
				</div>

				<div className="flex flex-col gap-5 p-6 sm:p-8">
					{errorMessage && (
						<div role="alert" className={alertError}>
							<CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
							{errorMessage}
						</div>
					)}
					<a
						href={`/auth/login/discord?callbackUrl=${encodeURIComponent(callbackUrl)}`}
						className={`${btnDiscord} w-full`}
					>
						<DiscordMark className="size-5 shrink-0" />
						Discord でログイン
					</a>

					<section
						className="flex flex-col gap-2.5 rounded-md border border-slate-200 bg-slate-50 p-4 text-sm"
						aria-labelledby="login-received-info"
					>
						<h2 id="login-received-info" className="font-bold">
							Digitart が Discord から受け取る情報
						</h2>
						<ul className="flex flex-col gap-2 text-slate-700">
							{RECEIVED_INFO.map((label) => (
								<li key={label} className="flex items-start gap-2">
									<Check className="mt-0.5 size-4 shrink-0 text-lime-800" aria-hidden="true" />
									{label}
								</li>
							))}
							<li className="flex items-start gap-2">
								<X className="mt-0.5 size-4 shrink-0 text-slate-600" aria-hidden="true" />
								パスワードやメッセージは受け取りません
							</li>
						</ul>
					</section>

					<PrivacyConsentNotice action="ログイン" />
				</div>
			</div>

			{/* 偽サイトに気づけるよう、正しいドメインをボタンの近くでも示す */}
			<p className="flex flex-wrap items-center justify-center gap-x-1.5 text-sm text-slate-600">
				<Lock className="size-3.5 shrink-0 text-lime-800" aria-hidden="true" />
				アドレスが
				<span className="font-mono font-medium text-heading">auth.digitart.jp</span>
				であることを確認してください
			</p>
			<p className="text-sm text-slate-600">
				まだ会員でない方は
				<Link href="/join" className={`${textLink} mx-1 inline-flex min-h-11 items-center text-slate-900`}>
					入会手続き
				</Link>
				へ
			</p>
		</main>
	);
}
