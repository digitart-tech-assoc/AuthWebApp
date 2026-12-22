import { renderUnavailablePage } from "./page.js";

// Cloudflare が VPS に接続できなかったことを示すステータス
const ORIGIN_DOWN_STATUSES = new Set([521, 522, 523]);
// VPS の起動直後に、アプリより先に立ち上がった ingress が返しうるステータス
const GATEWAY_ERROR_STATUSES = new Set([502, 503, 504]);

const RETRY_AFTER_SECONDS = 120;

export default {
	async fetch(request) {
		let response;
		try {
			response = await fetch(request);
		} catch {
			return createUnavailableResponse(request);
		}

		if (!isOriginUnavailable(response)) return response;

		await response.body?.cancel();
		return createUnavailableResponse(request);
	},
};

function isOriginUnavailable(response) {
	if (ORIGIN_DOWN_STATUSES.has(response.status)) return true;

	// Backend / Frontend は Discord API の失敗などを JSON の 502・503 で返す。画面側がその内容を使うため差し替えない
	const contentType = response.headers.get("content-type") ?? "";
	return GATEWAY_ERROR_STATUSES.has(response.status) && !contentType.includes("application/json");
}

function createUnavailableResponse(request) {
	const headers = {
		"Cache-Control": "no-store",
		"Retry-After": String(RETRY_AFTER_SECONDS),
		Vary: "Accept",
	};

	// 画面遷移には HTML、fetch による API 呼び出しには JSON を返す
	const acceptsHtml = (request.headers.get("accept") ?? "").includes("text/html");
	const contentType = acceptsHtml ? "text/html; charset=utf-8" : "application/json; charset=utf-8";
	const body = acceptsHtml
		? renderUnavailablePage()
		: JSON.stringify({ ok: false, detail: "Service temporarily unavailable" });

	return new Response(request.method === "HEAD" ? null : body, {
		status: 503,
		headers: { ...headers, "Content-Type": contentType },
	});
}
