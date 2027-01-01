import { NextResponse } from "next/server";

import { getBackendAuthorizationHeader, getSessionRole } from "@/lib/backendAuth";
import { fetchBackend } from "@/lib/backendFetch";
import { isAdmin } from "@/lib/permissions";

export async function POST() {
	let sent = false;
	try {
		const role = await getSessionRole();
		// バックエンドの /api/v1/roles/push は admin 限定（呼び出し元は admin 向けの RoleAccordion のみ）
		if (!isAdmin(role)) {
			return NextResponse.json({ ok: false, detail: "Forbidden" }, { status: 403 });
		}

		const authorization = await getBackendAuthorizationHeader();
		if (!authorization) {
			return NextResponse.json({ ok: false, detail: "Unauthorized" }, { status: 401 });
		}

		sent = true;
		const res = await fetchBackend("/api/v1/roles/push", {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				Authorization: authorization,
			},
			cache: "no-store",
		});
		const body = (await res.json()) as {
			ok?: boolean;
			updated?: number;
			created?: number;
			deleted?: number;
			reordered?: number;
			skipped_members?: number;
			role_limit_reached?: boolean;
			missing_membership_types?: string[];
			guild_id?: string;
			detail?: unknown;
			errors?: string[];
		};
		return NextResponse.json(body, { status: res.status });
	} catch {
		// 送信後に失敗したとき（Node.js の fetch は応答を 300 秒までしか待たない）は、Backend で反映が続いている可能性がある（#180）
		const detail = sent
			? { code: "push_result_unknown", message: "frontend push proxy failed" }
			: "frontend push proxy failed";
		return NextResponse.json({ ok: false, detail }, { status: 502 });
	}
}
