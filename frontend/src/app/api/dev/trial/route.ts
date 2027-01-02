import { NextResponse } from "next/server";
import { getBackendAuthorizationHeader } from "@/lib/backendAuth";
import { fetchBackend } from "@/lib/backendFetch";

/** 本入会を試す（POST: 記録を保存して始める / DELETE: 元に戻す） */
async function proxy(method: "POST" | "DELETE", body?: string) {
	// 開発環境以外では 404 を返して遮断
	if (process.env.NODE_ENV !== "development") {
		return NextResponse.json({ detail: "Not found" }, { status: 404 });
	}

	try {
		const authorization = await getBackendAuthorizationHeader();
		if (!authorization) {
			return NextResponse.json({ detail: "ログインしていません。" }, { status: 401 });
		}

		const res = await fetchBackend("/api/v1/dev/trial", {
			method,
			headers: { "Content-Type": "application/json", Authorization: authorization },
			body,
			cache: "no-store",
		});
		return NextResponse.json(await res.json(), { status: res.status });
	} catch (error) {
		console.error("[api/dev/trial] Proxy error:", error);
		return NextResponse.json({ detail: "Proxy failed" }, { status: 502 });
	}
}

export async function POST(request: Request) {
	return proxy("POST", await request.text());
}

export async function DELETE() {
	return proxy("DELETE");
}
