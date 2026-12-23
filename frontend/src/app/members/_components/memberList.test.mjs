import assert from "node:assert/strict";
import { test } from "node:test";
import { exportTargetsOf, filterMembers, fiscalYear, formatDate, memberName, paginate, sortByNewest, toCsv } from "./memberList.ts";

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

test("表示名・ユーザー名の部分一致で絞り込む", () => {
  assert.deepEqual(ids(filterMembers(members, "SAMPLE", "all")), ["1001", "1002"]);
  assert.deepEqual(ids(filterMembers(members, "見本", "all")), ["1001"]);
  assert.deepEqual(ids(filterMembers(members, " two ", "all")), ["1002"]);
  assert.deepEqual(ids(filterMembers(members, "該当なし", "all")), []);
});

test("入会費の状態で絞り込み、検索語と組み合わせられる", () => {
  assert.deepEqual(ids(filterMembers(members, "", "all")), ["1001", "1002", "2003"]);
  assert.deepEqual(ids(filterMembers(members, "", "paid")), ["1001"]);
  assert.deepEqual(ids(filterMembers(members, "", "unpaid")), ["1002", "2003"]);
  assert.deepEqual(ids(filterMembers(members, "sample", "unpaid")), ["1002"]);
});

test("仮入会日の新しい順に並べ、仮入会日がない人は最後にする", () => {
  assert.deepEqual(ids(sortByNewest(members)), ["1002", "1001", "2003"]);
});

test("ページに分け、範囲外のページは端のページに直す", () => {
  const items = [1, 2, 3, 4, 5];
  assert.deepEqual(paginate(items, 1, 2), { rows: [1, 2], page: 1, pageCount: 3, from: 1, to: 2 });
  assert.deepEqual(paginate(items, 9, 2), { rows: [5], page: 3, pageCount: 3, from: 5, to: 5 });
  assert.deepEqual(paginate([], 1, 2), { rows: [], page: 1, pageCount: 1, from: 0, to: 0 });
});

test("名前は表示名を優先し、なければユーザー名にする", () => {
  assert.deepEqual(members.map(memberName), ["見本 一", "sample_two", ""]);
});

test("日付は日本時間で示し、年度は 4 月に切り替わる", () => {
  assert.equal(formatDate("2026-03-31T15:00:00Z"), "2026-04-01");
  assert.equal(formatDate(null), "");
  assert.equal(fiscalYear(new Date("2026-03-31T14:59:59Z")), 2025);
  assert.equal(fiscalYear(new Date("2026-03-31T15:00:00Z")), 2026);
});

test("CSV は引用符を重ね、数式になる値を無効にする", () => {
  const csv = toCsv([members[0], member("3001", "x", '=1+"a"', false)]);
  assert.equal(
    csv,
    '\uFEFF"Discord 名","仮入会日","入会費","本入会"\r\n"見本 一","2026-04-01","支払済み","未申請"\r\n"\'=1+""a""","","未払い","未申請"\r\n',
  );
});

test("書き出すのは選択した人で、選択がなければ絞り込んだ全員", () => {
  assert.deepEqual(ids(exportTargetsOf(members, new Set())), ["1001", "1002", "2003"]);
  assert.deepEqual(ids(exportTargetsOf(members, new Set(["1002"]))), ["1002"]);
});

test("選択した人が清算で絞り込みから外れても、残りの全員を書き出さない", () => {
  const settled = members.map((m) => (m.discord_id === "1002" ? { ...m, is_paid: true } : m));
  const unpaid = filterMembers(settled, "", "unpaid");
  assert.deepEqual(ids(unpaid), ["2003"]);
  assert.deepEqual(ids(exportTargetsOf(unpaid, new Set(["1002"]))), []);
});
