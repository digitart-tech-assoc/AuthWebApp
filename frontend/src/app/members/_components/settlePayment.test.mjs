import assert from "node:assert/strict";
import { test } from "node:test";
import { settlePayment } from "./settlePayment.ts";

/** 呼ばれた順番を記録して実行する */
async function run(register) {
  const calls = [];
  await settlePayment({
    register,
    onSettled: (result) => calls.push(`settled:${result.ok ? "ok" : result.code}`),
    reload: async () => {
      calls.push("reload");
    },
  });
  return calls;
}

test("清算に成功したら、結果を示してから一覧を読み込み直す", async () => {
  assert.deepEqual(await run(async () => ({ ok: true })), ["settled:ok", "reload"]);
});

test("ほかの管理者が先に記録していたら、失敗として示し、一覧を読み込み直す", async () => {
  assert.deepEqual(await run(async () => ({ ok: false, code: "already_recorded" })), ["settled:already_recorded", "reload"]);
});

test("清算に失敗したら、一覧を読み込み直さない", async () => {
  assert.deepEqual(await run(async () => ({ ok: false, code: null })), ["settled:null"]);
  assert.deepEqual(
    await run(async () => {
      throw new Error("registration failed: 500");
    }),
    ["settled:null"],
  );
});
