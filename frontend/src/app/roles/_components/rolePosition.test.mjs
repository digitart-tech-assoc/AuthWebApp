import assert from "node:assert/strict";
import { test } from "node:test";
import { calcNewRoleInsertionIndex } from "./rolePosition.ts";

const role = (role_id, position, category_id, bot_movable = true) => ({ role_id, position, category_id, bot_movable });
const categories = [{ id: "c1", display_order: 0 }, { id: "c2", display_order: 1 }];

test("カテゴリの末尾のロールの下に入れる", () => {
  const roles = [role("a", 4, "c1"), role("b", 3, "c1"), role("c", 2, "c2")];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 2);
  assert.equal(calcNewRoleInsertionIndex(roles, categories, null), 3);
});

test("Bot が並び替えられないロールより上には入れない", () => {
  const roles = [role("top", 4, "c1", false), role("bot", 3, null, false), role("c", 2, "c2")];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 2);
  // 並び替えられるロールがなければ最下部に入れる
  assert.equal(calcNewRoleInsertionIndex(roles.slice(0, 2), categories, "c1"), 2);
});

// Backend の test_new_role_is_placed_below_top_role_of_bot と同じ例・同じ結果にする（#213）
test("Bot が統合ロールより上のロールを持つときは、そのロールを基準にする", () => {
  const roles = [role("tool", 4, null, false), role("1", 3, "c1"), role("2", 2, "c1"), role("bot", 1, null)];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 3);
  const above = [role("1", 4, "c1", false), role("tool", 3, null, false), role("bot", 2, null), role("5", 1, null)];
  assert.equal(calcNewRoleInsertionIndex(above, categories, "c1"), 2);
});
