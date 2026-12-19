import assert from "node:assert/strict";
import { test } from "node:test";
import { filterMembers, paginate, sortByNewest } from "./memberList.ts";

const member = (discord_id, discord_username, discord_display_name, is_paid, assigned_at = null) => ({
  discord_id,
  discord_username,
  discord_display_name,
  is_paid,
  assigned_at,
  user_id: null,
  supabase_user_id: null,
});

const members = [
  member("1001", "Sample_One", "見本 一", true, "2026-04-01T00:00:00Z"),
  member("1002", "sample_two", null, false, "2026-04-03T00:00:00Z"),
  member("2003", undefined, undefined, false),
];
const ids = (list) => list.map((m) => m.discord_id);

test("ユーザー名・表示名・Discord ID の部分一致で絞り込む", () => {
  assert.deepEqual(ids(filterMembers(members, "SAMPLE", "all")), ["1001", "1002"]);
  assert.deepEqual(ids(filterMembers(members, "見本", "all")), ["1001"]);
  assert.deepEqual(ids(filterMembers(members, " 2003 ", "all")), ["2003"]);
  assert.deepEqual(ids(filterMembers(members, "該当なし", "all")), []);
});

test("入会費の状態で絞り込み、検索語と組み合わせられる", () => {
  assert.deepEqual(ids(filterMembers(members, "", "all")), ["1001", "1002", "2003"]);
  assert.deepEqual(ids(filterMembers(members, "", "paid")), ["1001"]);
  assert.deepEqual(ids(filterMembers(members, "", "unpaid")), ["1002", "2003"]);
  assert.deepEqual(ids(filterMembers(members, "sample", "unpaid")), ["1002"]);
});

test("登録日の新しい順に並べ、登録日がない人は最後にする", () => {
  assert.deepEqual(ids(sortByNewest(members)), ["1002", "1001", "2003"]);
});

test("ページに分け、範囲外のページは端のページに直す", () => {
  const items = [1, 2, 3, 4, 5];
  assert.deepEqual(paginate(items, 1, 2), { rows: [1, 2], page: 1, pageCount: 3, from: 1, to: 2 });
  assert.deepEqual(paginate(items, 9, 2), { rows: [5], page: 3, pageCount: 3, from: 5, to: 5 });
  assert.deepEqual(paginate([], 1, 2), { rows: [], page: 1, pageCount: 1, from: 0, to: 0 });
});
