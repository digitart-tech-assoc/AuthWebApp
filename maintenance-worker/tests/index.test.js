import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";

import worker from "../src/index.js";

const URL_UNDER_TEST = "https://auth.digitart.jp/join/form";

afterEach(() => mock.restoreAll());

function mockOrigin(implementation) {
	return mock.method(globalThis, "fetch", implementation);
}

function request(accept, init = {}) {
	return new Request(URL_UNDER_TEST, { ...init, headers: { Accept: accept } });
}

for (const status of [200, 302, 404, 500]) {
	test(`${status} はそのまま返す`, async () => {
		const origin = new Response(null, { status, headers: { "Set-Cookie": "a=b" } });
		const originFetch = mockOrigin(async () => origin);
		const req = request("text/html");

		assert.equal(await worker.fetch(req), origin);
		assert.equal(originFetch.mock.callCount(), 1);
		assert.equal(originFetch.mock.calls[0].arguments[0], req);
	});
}

for (const status of [502, 503]) {
	test(`アプリが返す JSON の ${status} はそのまま返す`, async () => {
		const origin = Response.json({ detail: "Discord sync failed" }, { status });
		mockOrigin(async () => origin);

		assert.equal(await worker.fetch(request("text/html")), origin);
	});
}

for (const status of [502, 503, 504, 521, 522, 523]) {
	test(`${status} は案内画面に差し替える`, async () => {
		mockOrigin(async () => new Response("error", { status, headers: { "Content-Type": "text/plain" } }));

		const res = await worker.fetch(request("text/html,application/xhtml+xml"));

		assert.equal(res.status, 503);
		assert.equal(res.headers.get("content-type"), "text/html; charset=utf-8");
		assert.equal(res.headers.get("cache-control"), "no-store");
		assert.equal(res.headers.get("retry-after"), "120");
		assert.match(await res.text(), /ただいまご利用いただけません/);
	});
}

test("fetch が失敗したときも案内画面を返す", async () => {
	mockOrigin(async () => {
		throw new Error("connection lost");
	});

	const res = await worker.fetch(request("text/html"));

	assert.equal(res.status, 503);
	assert.match(await res.text(), /ただいまご利用いただけません/);
});

test("API 呼び出しには JSON を返す（Cloudflare が JSON の 522 を返した場合も含む）", async () => {
	mockOrigin(async () => Response.json({ error_code: 522 }, { status: 522 }));

	const res = await worker.fetch(request("application/json", { method: "POST", body: "{}" }));

	assert.equal(res.status, 503);
	assert.deepEqual(await res.json(), { ok: false, detail: "Service temporarily unavailable" });
});

test("HEAD には本文を付けない", async () => {
	mockOrigin(async () => new Response(null, { status: 522 }));

	const res = await worker.fetch(request("text/html", { method: "HEAD" }));

	assert.equal(res.status, 503);
	assert.equal(res.body, null);
});
