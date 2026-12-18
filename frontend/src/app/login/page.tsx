// 役割: ログイン (/login)

import type { Metadata } from "next";
import { CircleAlert } from "lucide-react";
import DiscordMark from "@/components/site/DiscordMark";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { alertError, btnDiscord, panel } from "@/components/site/siteStyles";

export const metadata: Metadata = {
	title: "ログイン | Digitart サークル認証システム",
};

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

			<div className="grid items-start gap-6 lg:grid-cols-3">
				<div className={`${panel} flex flex-col gap-5.5 lg:col-span-2`}>
					{errorMessage && (
						<div role="alert" className={alertError}>
							<CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
							{errorMessage}
						</div>
					)}
					<PrivacyConsentNotice action="ログイン" />
					<a
						href={`/auth/login/discord?callbackUrl=${encodeURIComponent(callbackUrl)}`}
						className={`${btnDiscord} w-full sm:w-fit`}
					>
						<DiscordMark className="size-5 shrink-0" />
						Discord でログイン
					</a>
				</div>
			</div>
		</main>
	);
}
