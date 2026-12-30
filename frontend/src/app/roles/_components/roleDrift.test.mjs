import assert from "node:assert/strict";
import { test } from "node:test";
import { summarizeDrift } from "./roleDrift.ts";

const role = (role_id, o = {}) => ({ role_id, name: "role", color: "#000000", hoist: false, mentionable: false, permissions: 0, ...o });
const drift = (o) => ({ changed: [], added: [], removed: [], ...o });
const changed = (discord) => drift({ changed: [{ role_id: "1", name: "advisor", discord }] });

test("Discord の値と、保存で上書きする値を並べる", () => {
  const result = summarizeDrift(changed({ permissions: 8, hoist: true }), [role("1")]);
  assert.deepEqual(result.changed, [
    { roleId: "1", name: "advisor", details: ["メンバーを分けて表示: オン → オフ", "権限: 8 → 0"] },
  ]);
});

test("画面で Discord と同じ値に編集した変更は出さない", () => {
  assert.deepEqual(summarizeDrift(changed({ permissions: 8, color: "#FFAA00" }), [role("1", { permissions: 8, color: "#ffaa00" })]).changed, []);
});

test("名前は大文字と小文字を区別する", () => {
  assert.equal(summarizeDrift(changed({ name: "Role" }), [role("1")]).changed.length, 1);
});

test("画面で削除したロールは出さない", () => {
  const result = summarizeDrift(
    { ...changed({ permissions: 8 }), removed: [{ role_id: "2", name: "b", recreated: true }] }, [],
  );
  assert.deepEqual(result, { changed: [], added: [], removed: [] });
});

test("会員種別のロールは、作り直されないことを示す", () => {
  const removed = [{ role_id: "1", name: "a", recreated: true }, { role_id: "2", name: "member", recreated: false }];
  const result = summarizeDrift(drift({ removed }), [role("1"), role("2")]);
  assert.deepEqual(result.removed.map((r) => r.details.length), [0, 1]);
});

test("保存済みのロールをそのまま送るときは、失われる変更をすべて出す", () => {
  const result = summarizeDrift(
    drift({
      changed: [{ role_id: "1", name: "a", discord: { name: "b" } }],
      added: [{ role_id: "9", name: "new" }],
      removed: [{ role_id: "2", name: "c", recreated: true }],
    }),
    [role("1", { name: "a" }), role("2")],
  );
  assert.deepEqual([result.changed, result.added, result.removed].map((items) => items.map((r) => r.roleId)), [["1"], ["9"], ["2"]]);
  assert.deepEqual(result.changed[0].details, ["名前: b → a"]);
});
