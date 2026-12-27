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
test("Discord にないロールの場所を使って、Bot の最上位ロールより上へ並び替えられない", () => {
  const roles = [role("old", 5, null), role("1", 4, null, true), role("bot", 3, null, true), role("5", 2, null), role("6", 1, null)];
  // 6 は、動かせる中で一番上（Bot の直下）に入る
  assert.deepEqual(ids(reorderRoles(roles, ["6", "old", "1", "bot", "5"])), ["old", "1", "bot", "6", "5"]);
  // すでに一番上なら変わらない
  assert.equal(reorderRoles(roles, ["5", "old", "1", "bot", "6"]), null);
  // old を下げたとき、入れ替わりで 5 が上がることもない（同じカテゴリの一覧だけを並び替えた場合）
  assert.deepEqual(ids(reorderRoles(roles, ["5", "old"])), ["1", "bot", "5", "old", "6"]);
  // old 自体は下げられる
  assert.deepEqual(ids(reorderRoles(roles, ["1", "bot", "5", "old", "6"])), ["1", "bot", "5", "old", "6"]);
});

test("Bot が動かせないロール同士の順序は変えない", () => {
  const roles = [role("old", 5, "c1"), role("x", 4, "c2", true), role("y", 3, "c1", true), role("bot", 2, null, true), role("5", 1, "c1")];
  assert.deepEqual(ids(reorderRoles(roles, ["y", "5", "old"])), ["x", "y", "bot", "5", "old"]);
});
