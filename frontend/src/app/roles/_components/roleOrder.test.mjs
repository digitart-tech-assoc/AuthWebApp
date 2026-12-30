import assert from "node:assert/strict";
import { test } from "node:test";
import { moveToCategory, nextDisplayOrder, positionAtBottom, reorderInCategory, sortRoles } from "./roleOrder.ts";

const role = (role_id, position, category_id = null, is_locked = false, name = "role") =>
  ({ role_id, position, category_id, is_locked, name });
const categories = [{ id: "c2", name: "b", display_order: 1 }, { id: "c1", name: "a", display_order: 0 }];
const ids = (roles) => sortRoles(roles, categories).map((r) => r.role_id);
const positions = (roles) => Object.fromEntries(roles.map((r) => [r.role_id, r.position]));

test("Bot 以上・カテゴリ順・未分類の順に並べる", () => {
  const roles = [
    role("none", 99), role("c2-low", 1, "c2"), role("c2-high", 50, "c2"), role("c1-role", -3, "c1"),
    role("bot", 10, "c2", true), role("admin", 11, null, true), role("unknown", 98, "deleted"),
  ];
  assert.deepEqual(ids(roles), ["admin", "bot", "c1-role", "c2-high", "c2-low", "none", "unknown"]);
});

test("position が同じなら名前、ID の順に並べる", () => {
  assert.deepEqual(ids([role("2", 1, "c1", false, "b"), role("1", 1, "c1", false, "b"), role("3", 1, "c1", false, "a")]), ["3", "1", "2"]);
});

test("末尾の position は、同じカテゴリの最小値より 1 小さい", () => {
  const roles = [role("a", 5, "c1"), role("b", 3, "c1"), role("c", 1, "c1", true), role("d", 0, "c2")];
  assert.equal(positionAtBottom(roles, "c1"), 2);
  assert.equal(positionAtBottom(roles, "c2"), -1);
  assert.equal(positionAtBottom(roles, null), 1);
});

test("カテゴリを移すと、順序を保って末尾に入り、ほかのロールは変わらない", () => {
  const roles = [role("a", 5, "c1"), role("b", 4, "c1"), role("c", 9, "c2"), role("d", 8, "c2"), role("bot", 20, "c1", true)];
  const next = moveToCategory(roles, categories, new Set(["a", "b", "bot", "d"]), "c2");
  assert.deepEqual(positions(next), { a: 7, b: 6, c: 9, d: 8, bot: 20 });
  assert.deepEqual(ids(next), ["bot", "c", "d", "a", "b"]);
  assert.equal(next[2], roles[2]);
});

test("カテゴリ内の並び替えは、同じカテゴリの position だけを入れ替える", () => {
  const roles = [role("a", 9, "c1"), role("b", 5, "c1"), role("c", 2, "c1"), role("other", 7, "c2"), role("bot", 20, "c1", true)];
  const next = reorderInCategory(roles, categories, ["bot", "c", "a", "b"]);
  assert.deepEqual(positions(next), { a: 5, b: 2, c: 9, other: 7, bot: 20 });
  assert.equal(next[3], roles[3]);
});

test("検索で一部だけ出ているときは、出ていないロールの場所を変えない", () => {
  const roles = [role("a", 4, "c1"), role("hidden", 3, "c1"), role("b", 2, "c1")];
  assert.deepEqual(ids(reorderInCategory(roles, categories, ["b", "a"])), ["b", "hidden", "a"]);
});

test("position が重複していても、並び替えた順になる", () => {
  const roles = [role("a", 1, "c1"), role("b", 1, "c1"), role("c", 1, "c1")];
  assert.deepEqual(ids(reorderInCategory(roles, categories, ["c", "a", "b"])), ["c", "a", "b"]);
});

test("別のカテゴリのロールが混ざっているときは変えない", () => {
  const roles = [role("a", 2, "c1"), role("b", 1, "c2")];
  assert.equal(reorderInCategory(roles, categories, ["b", "a"]), null);
});

test("順序が変わらない並び替えでは null を返す", () => {
  const roles = [role("a", 1, "c1"), role("b", 1, "c1"), role("bot", 20, "c1", true)];
  // 「a」を Bot 以上のロールの上へドロップしたとき
  assert.equal(reorderInCategory(roles, categories, ["a", "bot", "b"]), null);
  assert.equal(reorderInCategory(roles, categories, ["bot"]), null);
});

test("カテゴリを削除した後に作ったカテゴリも、一番下に並ぶ", () => {
  const rest = [{ id: "y", name: "Y", display_order: 1 }, { id: "z", name: "Z", display_order: 2 }];
  const next = [...rest, { id: "new", name: "A", display_order: nextDisplayOrder(rest) }];
  assert.deepEqual(sortRoles([role("a", 1, "new"), role("z", 1, "z")], next).map((r) => r.role_id), ["z", "a"]);
  assert.equal(nextDisplayOrder([]), 0);
});
