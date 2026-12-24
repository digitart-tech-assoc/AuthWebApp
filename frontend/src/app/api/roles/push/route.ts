import { NextResponse } from "next/server";

import { getBackendAuthorizationHeader, getSessionRole } from "@/lib/backendAuth";
import { fetchBackend } from "@/lib/backendFetch";
import { isAdmin } from "@/lib/permissions";

export async function POST() {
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
			detail?: string;
			errors?: string[];
		};
		return NextResponse.json(body, { status: res.status });
	} catch {
		return NextResponse.json({ ok: false, detail: "frontend push proxy failed" }, { status: 502 });
	}
}
