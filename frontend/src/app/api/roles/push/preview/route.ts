import { NextResponse } from "next/server";

import { getBackendAuthorizationHeader, getSessionRole } from "@/lib/backendAuth";
import { fetchBackend } from "@/lib/backendFetch";
import { isAdmin } from "@/lib/permissions";

export async function GET() {
	try {
		// バックエンドの /api/v1/roles/push/preview は admin 限定
		if (!isAdmin(await getSessionRole())) {
			return NextResponse.json({ detail: "Forbidden" }, { status: 403 });
		}

		const authorization = await getBackendAuthorizationHeader();
		if (!authorization) {
			return NextResponse.json({ detail: "Unauthorized" }, { status: 401 });
		}

		const res = await fetchBackend("/api/v1/roles/push/preview", {
			headers: { Authorization: authorization },
			cache: "no-store",
		});
		return NextResponse.json(await res.json(), { status: res.status });
	} catch {
		return NextResponse.json({ detail: "frontend push preview proxy failed" }, { status: 502 });
	}
}
