import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { pushRolesToDiscord } from "./roles.ts";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
});

const respond = (body, status) => {
  globalThis.fetch = async () => new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
};

test("成功と、一部の操作の失敗は、応答の内容をそのまま返す", async () => {
  respond({ ok: true, updated: 2 }, 200);
  assert.deepEqual(await pushRolesToDiscord(), { ok: true, updated: 2 });
  respond({ ok: false, errors: ["x"] }, 200);
  assert.deepEqual(await pushRolesToDiscord(), { ok: false, errors: ["x"] });
});

test("別の push の実行中（409）は in_progress を返す（#180）", async () => {
  respond({ detail: { code: "push_in_progress", message: "Another push is in progress" } }, 409);
  assert.deepEqual(await pushRolesToDiscord(), { ok: false, pending: "in_progress" });
});

test("結果を受け取れなかったときは、例外にせず unknown を返す（#180）", async () => {
  respond("<html>504 Gateway Timeout</html>", 504);
  assert.deepEqual(await pushRolesToDiscord(), { ok: false, pending: "unknown" });
  respond({ ok: false, detail: { code: "push_result_unknown" } }, 502);
  assert.deepEqual(await pushRolesToDiscord(), { ok: false, pending: "unknown" });
  globalThis.fetch = async () => {
    throw new TypeError("Failed to fetch");
  };
  assert.deepEqual(await pushRolesToDiscord(), { ok: false, pending: "unknown" });
});

test("Discord からロールを取得できなかった 502 は、反映していないため失敗として返す", async () => {
  respond({ detail: "Failed to fetch roles from Discord" }, 502);
  const result = await pushRolesToDiscord();
  assert.equal(result.ok, false);
  assert.equal(result.pending, undefined);
});
