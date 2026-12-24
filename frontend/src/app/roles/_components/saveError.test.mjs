import assert from "node:assert/strict";
import { test } from "node:test";
import { pushErrorMessage } from "./saveError.ts";

const RETRY = "時間をおいて再度お試しください";
const DO_NOT_SAVE = "更新が終わるまで保存せず、システム管理者に連絡してください";
const DELETE_AND_SAVE = "不要なロールを削除して保存";

test("原因が分からない失敗は、件数と再試行の案内を出す", () => {
  assert.equal(
    pushErrorMessage({ ok: false, errors: ["secret detail"], role_limit_reached: false, missing_membership_types: [] }),
    `DB保存は完了しましたが、Discordへの反映に失敗しました（1 件）。${RETRY}。`,
  );
  // 502 など、項目のない応答
  assert.equal(pushErrorMessage({ ok: false }), `DB保存は完了しましたが、Discordへの反映に失敗しました。${RETRY}。`);
});

test("ロール数の上限だけのときは、削除して保存する案内を出す", () => {
  const message = pushErrorMessage({ errors: ["x"], role_limit_reached: true });
  assert.ok(message.includes(DELETE_AND_SAVE));
  assert.ok(!message.includes(RETRY));
});

test("会員種別のロールがないときは、種別を示し、再試行を勧めない", () => {
  const types = ["admin", "member", "obog", "sub_user", "pre_member"];
  const message = pushErrorMessage({ errors: types, missing_membership_types: types });
  assert.ok(message.includes("（5 件）"));
  assert.ok(message.includes("会員種別（admin、member、OB/OG、sub垢、pre-member）のロールが Discord に見つかりません"));
  assert.ok(message.includes(DO_NOT_SAVE));
  assert.ok(!message.includes(RETRY));
  assert.ok(!message.includes(DELETE_AND_SAVE));
});

test("両方が原因のときは、ID の更新を先に行うよう案内する", () => {
  const message = pushErrorMessage({ errors: ["x", "y"], role_limit_reached: true, missing_membership_types: ["member"] });
  assert.ok(message.includes(DO_NOT_SAVE));
  assert.ok(message.includes("ID の更新が終わってから、不要なロールを削除して保存してください"));
  assert.ok(message.indexOf(DO_NOT_SAVE) < message.indexOf(DELETE_AND_SAVE));
});

test("画面で扱わない種別の値は表示しない", () => {
  const message = pushErrorMessage({ errors: ["x"], missing_membership_types: ["member", "unknown_type"] });
  assert.ok(message.includes("会員種別のロールが Discord に見つかりません"));
  assert.ok(!message.includes("unknown_type"));
});
