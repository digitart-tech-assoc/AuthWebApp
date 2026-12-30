import assert from "node:assert/strict";
import { test } from "node:test";
import { discordName, exportTargetsOf, filterMembers, fiscalYear, formatDate, formatDateTime, formTypeLabel, memberName, NO_FILTERS, paginate, paymentStatus, searchMembers, sortByNewest, toCsv } from "./memberList.ts";

const member = (discord_id, discord_username, discord_display_name, is_paid, assigned_at = null, extra = {}) => ({
  discord_id,
  discord_username,
  discord_display_name,
  is_paid,
  assigned_at,
  user_id: null,
  supabase_user_id: null,
  name: null,
  student_number: null,
  form_type: null,
  join_status: "not_applied",
  joined_at: null,
  ...extra,
});
const filter = (list, filters) => filterMembers(list, { ...NO_FILTERS, ...filters });
const student = member("4001", "sample_four", null, true, "2026-04-02T00:00:00Z", {
  name: "見本 四",
  student_number: "1A125001",
  form_type: "aoyama-student",
});
const joined = member("5001", "sample_five", null, true, null, {
  form_type: "prospective-student",
  join_status: "completed",
  joined_at: "2026-04-04T00:00:00Z",
});

const members = [
  member("1001", "Sample_One", "見本 一", true, "2026-04-01T00:00:00Z"),
  member("1002", "sample_two", null, false, "2026-04-03T00:00:00Z"),
  member("2003", undefined, undefined, false),
];
const ids = (list) => list.map((m) => m.discord_id);

test("学生番号・氏名・Discord 名の部分一致で探し、全角や空白の違いは無視する", () => {
  const list = [...members, student];
  const search = (query) => ids(searchMembers(list, query));
  assert.deepEqual(search("125001"), ["4001"]);
  assert.deepEqual(search("１ａ１２５"), ["4001"]);
  assert.deepEqual(search("見本四"), ["4001"]);
  assert.deepEqual(search("見本　一"), ["1001"]);
  assert.deepEqual(search(" TWO "), ["1002"]);
  assert.deepEqual(search("該当なし"), []);
  assert.deepEqual(search(" "), []);
});

test("検索結果は、未払いの人を先に出す", () => {
  assert.deepEqual(ids(searchMembers([...members, student], "sample")), ["1002", "1001", "4001"]);
  // 本入会を終えた人は、支払いの記録がなくても未払いとして扱わない
  assert.deepEqual(ids(searchMembers([{ ...joined, is_paid: false }, ...members], "sample")), ["1002", "5001", "1001"]);
});

test("入会費の状態で絞り込む", () => {
  assert.deepEqual(ids(filter(members, { payment: "all" })), ["1001", "1002", "2003"]);
  assert.deepEqual(ids(filter(members, { payment: "paid" })), ["1001"]);
  assert.deepEqual(ids(filter(members, { payment: "unpaid" })), ["1002", "2003"]);
});

test("本入会を終えた人は、支払いの記録の有無によらず入会費の対象外にする", () => {
  const unrecorded = { ...joined, discord_id: "5002", is_paid: false };
  assert.deepEqual([student, members[1], joined, unrecorded].map(paymentStatus), ["paid", "unpaid", null, null]);
  const list = [...members, joined, unrecorded];
  assert.deepEqual(ids(filter(list, { payment: "paid" })), ["1001"]);
  assert.deepEqual(ids(filter(list, { payment: "unpaid" })), ["1002", "2003"]);
  assert.deepEqual(ids(filter(list, { payment: "all" })), ["1001", "1002", "2003", "5001", "5002"]);
});

test("区分と本入会の状態で絞り込む", () => {
  const list = [members[0], student, joined];
  assert.deepEqual(ids(filter(list, { formType: "aoyama-student" })), ["4001"]);
  assert.deepEqual(ids(filter(list, { formType: "none" })), ["1001"]);
  assert.deepEqual(ids(filter(list, { joinStatus: "completed" })), ["5001"]);
  assert.deepEqual(ids(filter(list, { joinStatus: "not_applied", formType: "prospective-student" })), []);
});

test("氏名と区分は申請と結び付いた人だけに出し、ほかは Discord 名を使う", () => {
  assert.deepEqual([memberName(student), discordName(student), formTypeLabel(student)], ["見本 四", "sample_four", "在学生"]);
  assert.deepEqual([memberName(members[0]), formTypeLabel(members[0])], ["見本 一", ""]);
  assert.equal(formTypeLabel({ ...student, form_type: "contact" }), "その他");
});

test("本入会を終えた人は、本入会日で並べる", () => {
  assert.deepEqual(ids(sortByNewest([...members, joined])), ["5001", "1002", "1001", "2003"]);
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
  assert.equal(formatDateTime("2026-03-31T15:05:00Z"), "2026-04-01 00:05");
  assert.equal(fiscalYear(new Date("2026-03-31T14:59:59Z")), 2025);
  assert.equal(fiscalYear(new Date("2026-03-31T15:00:00Z")), 2026);
});

test("CSV は引用符を重ね、数式になる値を無効にする", () => {
  const csv = toCsv([student, member("3001", "x", '=1+"a"', false), joined]);
  assert.equal(
    csv,
    '\uFEFF"氏名","学生番号","区分","Discord 名","仮入会日","入会費","本入会"\r\n"見本 四","1A125001","在学生","sample_four","2026-04-02","支払済み","未申請"\r\n"","","","\'=1+""a""","","未払い","未申請"\r\n"","","入学見込み","sample_five","","—","完了"\r\n',
  );
});

test("書き出すのは選択した人で、選択がなければ絞り込んだ全員", () => {
  assert.deepEqual(ids(exportTargetsOf(members, new Set())), ["1001", "1002", "2003"]);
  assert.deepEqual(ids(exportTargetsOf(members, new Set(["1002"]))), ["1002"]);
});

test("選択した人が清算で絞り込みから外れても、残りの全員を書き出さない", () => {
  const settled = members.map((m) => (m.discord_id === "1002" ? { ...m, is_paid: true } : m));
  const unpaid = filter(settled, { payment: "unpaid" });
  assert.deepEqual(ids(unpaid), ["2003"]);
  assert.deepEqual(ids(exportTargetsOf(unpaid, new Set(["1002"]))), []);
});
