import assert from "node:assert/strict";
import { test } from "node:test";
import { calcNewRoleInsertionIndex } from "./rolePosition.ts";

const role = (role_id, position, category_id, bot_manageable = true) => ({ role_id, position, category_id, bot_manageable });
const categories = [{ id: "c1", display_order: 0 }, { id: "c2", display_order: 1 }];

test("カテゴリの末尾のロールの下に入れる", () => {
  const roles = [role("a", 4, "c1"), role("b", 3, "c1"), role("c", 2, "c2")];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 2);
  assert.equal(calcNewRoleInsertionIndex(roles, categories, null), 3);
});

test("Bot が操作できないロールより上には入れない", () => {
  const roles = [role("top", 4, "c1", false), role("bot", 3, null, false), role("c", 2, "c2")];
  assert.equal(calcNewRoleInsertionIndex(roles, categories, "c1"), 2);
  // 操作できるロールがなければ最下部に入れる
  assert.equal(calcNewRoleInsertionIndex(roles.slice(0, 2), categories, "c1"), 2);
});
