import assert from "node:assert/strict";
import { test } from "node:test";
import { calcNewRoleInsertionIndex } from "./rolePosition.ts";

const role = (role_id, position, category_id, is_locked = false) => ({ role_id, position, category_id, is_locked });
const categories = [{ id: "c1", display_order: 0 }, { id: "c2", display_order: 1 }];

test("カテゴリの末尾のロールの下に入れる", () => {
  const roles = [role("a", 4, "c1"), role("b", 3, "c1"), role("c", 2, "c2")];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 2);
  assert.equal(calcNewRoleInsertionIndex(roles, categories, null), 3);
});

test("Bot の最上位ロール以上のロールより上には入れない", () => {
  const roles = [role("top", 4, "c1", true), role("bot", 3, null, true), role("c", 2, "c2")];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 2);
  // Bot より下のロールがなければ最下部に入れる
  assert.equal(calcNewRoleInsertionIndex(roles.slice(0, 2), categories, "c1"), 2);
});

// Backend の test_new_role_is_placed_below_top_role_of_bot と同じ例・同じ結果にする（#213）
test("Bot が統合ロールより上のロールを持つときは、そのロールを基準にする", () => {
  const roles = [role("tool", 4, null, true), role("1", 3, "c1"), role("2", 2, "c1"), role("bot", 1, null)];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 3);
  const above = [role("1", 4, "c1", true), role("tool", 3, null, true), role("bot", 2, null), role("5", 1, null)];
  assert.equal(calcNewRoleInsertionIndex(above, categories, "c1"), 2);
  // Discord で削除されたロール（old）が上に残っていても、Bot より上には入れない
  const removed = [role("old", 4, null), role("1", 3, "c1", true), role("bot", 2, null, true), role("5", 1, null)];
  assert.equal(calcNewRoleInsertionIndex(removed, categories, "c1"), 3);
});
