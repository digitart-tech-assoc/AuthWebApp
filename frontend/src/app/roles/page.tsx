// 役割: ロール管理画面

import type { Metadata } from "next";
import { CircleAlert } from "lucide-react";
import { alertError } from "@/components/site/siteStyles";
import { createSupabaseServer } from "@/lib/supabase";
import { getBackendAuthorizationHeader } from "@/lib/backendAuth";
import { hasMemberPrivilege, isAdmin } from "@/lib/permissions";
import { fetchManifest } from "@/actions/manifest";
import RoleAccordion, { type PushResult } from "./_components/RoleAccordion";
import MemberSelfView from "./_components/MemberSelfView";
import { redirect } from "next/navigation";

export const metadata: Metadata = {
	title: "ロール管理 | Digitart サークル認証システム",
};

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

async function resolveUserInfoFromBackend(authorization: string): Promise<{ app_role: string; discord_id: string | null; display_name?: string; avatar?: string }> {
	try {
		const res = await fetch(`${BACKEND_URL}/api/v1/auth/me`, {
			headers: { Authorization: authorization },
			cache: "no-store",
		});
		if (res.ok) {
			const data = (await res.json());
			return { 
				app_role: data.app_role ?? "none", 
				discord_id: data.discord_id ?? null,
				display_name: data.display_name,
				avatar: data.avatar
			};
		}
	} catch {
		// フォールバック
	}
	return { app_role: "none", discord_id: null };
}

type SearchParamsType = {
	pushed?: string;
	updated?: string;
	created?: string;
	deleted?: string;
	reordered?: string;
	skipped_members?: string;
};

type RolesPageProps = {
	searchParams?: SearchParamsType | Promise<SearchParamsType>;
};

function toCount(value: string | undefined): number {
	const n = Number(value ?? "0");
	return Number.isFinite(n) && n > 0 ? n : 0;
}

/** Discord 送信後のリロード（RoleAccordion の executeSave）で付与されたクエリパラメータから結果を読む */
function parsePushResult(params: SearchParamsType | undefined): PushResult | null {
	if (params?.pushed !== "1") return null;
	return {
		updated: toCount(params.updated),
		created: toCount(params.created),
		deleted: toCount(params.deleted),
		reordered: toCount(params.reordered),
		skippedMembers: toCount(params.skipped_members),
	};
}

export default async function RolesPage({ searchParams }: RolesPageProps) {
	const supabase = await createSupabaseServer();
	const {
		data: { user },
	} = await supabase.auth.getUser();

	// middleware でルート保護済みだが、念のためSSR側でも確認
	if (!user) {
		redirect("/login?callbackUrl=%2Froles");
	}

	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) {
		redirect("/login?callbackUrl=%2Froles");
	}

	const { app_role: role, discord_id: myDiscordId, display_name: backendName, avatar: backendAvatar } = await resolveUserInfoFromBackend(authorization);

	const displayName =
		backendName ??
		user.user_metadata?.full_name ??
		user.user_metadata?.name ??
		user.email ??
		"不明";

	const avatarUrl: string | null = backendAvatar ? `https://cdn.discordapp.com/avatars/${myDiscordId}/${backendAvatar}.png` : (user.user_metadata?.avatar_url ?? null);

	let manifest;
	let accessError: string | null = null;
	try {
		manifest = await fetchManifest();
	} catch (error) {
		if (error instanceof Error && error.message === "unauthorized") {
			redirect("/login?callbackUrl=%2Froles");
		}
		if (error instanceof Error && error.message === "forbidden") {
			accessError =
				"このアカウントは現在メンバー権限として認識されていません。管理者に権限を確認してください。";
			manifest = { categories: [], roles: [], bot_permissions: null };
		} else {
			throw error;
		}
	}

	const params = await Promise.resolve(searchParams);
	const pushResult = parsePushResult(params);

	return (
		<main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-24">
			{accessError ? (
				<>
					<h1 className="text-3xl leading-snug font-bold">マイロール</h1>
					<div role="alert" className={alertError}>
						<CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
						{accessError}
					</div>
				</>
			) : null}

			{isAdmin(role) ? (
				<RoleAccordion
					categories={manifest.categories}
					roles={manifest.roles}
					botPermissions={manifest.bot_permissions}
					accessRole={role}
					pushResult={pushResult}
				/>
			) : hasMemberPrivilege(role) ? (
				<div className="grid items-start gap-6 lg:grid-cols-3">
					<MemberSelfView
						categories={manifest.categories}
						roles={manifest.roles}
						botControlUnknown={manifest.bot_permissions === null}
						myDiscordId={myDiscordId}
						displayName={displayName}
						avatarUrl={avatarUrl}
					/>
				</div>
			) : null}
		</main>
	);
}
