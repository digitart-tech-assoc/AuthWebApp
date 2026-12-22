import assert from "node:assert/strict";
import { test } from "node:test";
import { settlePayment } from "./settlePayment.ts";

/** 呼ばれた順番を記録して実行する */
async function run(register) {
  const calls = [];
  await settlePayment({
    register,
    onSettled: (ok) => calls.push(`settled:${ok}`),
    reload: async () => {
      calls.push("reload");
    },
  });
  return calls;
}

test("清算に成功したら、結果を示してから一覧を読み込み直す", async () => {
  assert.deepEqual(await run(async () => ({ ok: true })), ["settled:true", "reload"]);
});

test("清算に失敗したら、一覧を読み込み直さない", async () => {
  assert.deepEqual(await run(async () => ({ ok: false })), ["settled:false"]);
  assert.deepEqual(
    await run(async () => {
      throw new Error("registration failed: 500");
    }),
    ["settled:false"],
  );
});
