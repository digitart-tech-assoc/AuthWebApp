// 役割: /members のレイアウト（管理者の判定と、刷新済み画面の共通の枠）

import type { Metadata } from "next";
import { redirect } from "next/navigation";

import SiteShell from "@/components/site/SiteShell";
import { getSessionRole } from "@/lib/backendAuth";

export const metadata: Metadata = {
	title: "メンバー管理 | Digitart サークル認証システム",
};

export default async function MembersLayout({ children }: { children: React.ReactNode }) {
	let role: string;
	try {
		role = await getSessionRole();
	} catch {
		redirect("/login?callbackUrl=%2Fmembers");
	}
	if (role !== "admin") {
		redirect("/roles");
	}

	return <SiteShell current="members">{children}</SiteShell>;
}
