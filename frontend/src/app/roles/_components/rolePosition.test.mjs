import assert from "node:assert/strict";
import { test } from "node:test";
import { calcNewRoleInsertionIndex, reorderRoles } from "./rolePosition.ts";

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

const ids = (roles) => roles?.map((r) => r.role_id);

test("並び替えた順に position を振り直し、出ていないロールの場所は変えない", () => {
  const roles = [role("bot", 9, null, true), role("a", 7, "c1"), role("b", 5, "c2"), role("c", 3, "c1")];
  const next = reorderRoles(roles, ["c", "a"]);
  assert.deepEqual(next.map((r) => [r.role_id, r.position]), [["bot", 4], ["c", 3], ["b", 2], ["a", 1]]);
  assert.equal(reorderRoles(roles, ["a", "c"]), null);
});

// Discord で削除されたロール（old）が、Bot の最上位ロールより上に残っている並び
test("並び替えると、Bot の最上位ロール以上のロールが常に一番上になる", () => {
  const roles = [role("old", 5, null), role("1", 4, null, true), role("bot", 3, null, true), role("5", 2, null), role("6", 1, null)];
  assert.deepEqual(ids(reorderRoles(roles, ["6", "old", "1", "bot", "5"])), ["1", "bot", "6", "old", "5"]);
  assert.deepEqual(ids(reorderRoles(roles, ["5", "old", "1", "bot", "6"])), ["1", "bot", "5", "old", "6"]);
  // 同じカテゴリの一覧だけを並び替えた場合
  assert.deepEqual(ids(reorderRoles(roles, ["5", "old"])), ["1", "bot", "5", "old", "6"]);
});

// Discord で Bot より上へ動かしたロール（7）が、DB では一般のロールより下に残っている並び
test("DB の並びが Discord とずれていても、動かせるロールは指定した順に並び替えられる", () => {
  const roles = [role("bot", 5, null, true), role("1", 4, "c1"), role("2", 3, "c1"), role("7", 2, "c1", true), role("5", 1, null)];
  assert.deepEqual(ids(reorderRoles(roles, ["bot", "5", "1", "2", "7"])), ["bot", "7", "5", "1", "2"]);
});

test("Bot が動かせないロール同士の順序は変えない", () => {
  const roles = [role("old", 5, "c1"), role("x", 4, "c2", true), role("y", 3, "c1", true), role("bot", 2, null, true), role("5", 1, "c1")];
  assert.deepEqual(ids(reorderRoles(roles, ["y", "5", "old"])), ["x", "y", "bot", "5", "old"]);
});
