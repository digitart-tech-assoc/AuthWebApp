import assert from "node:assert/strict";
import { test } from "node:test";
import { actionLabel, applyErrorMessage, countActions, countYearEnd, filterYearEnd, gradeLabel, membershipLabel, postErrorMessage, startErrorMessage, yearEndPushErrorMessage } from "./yearEndList.ts";

const member = (discord_id, kind, answer = null, extra = {}) => ({
  discord_id,
  kind,
  answer,
  after_leaving: null,
  student_number: "1A123001",
  grade: 4,
  membership_types: ["member"],
  ...extra,
});
const members = [
  member("1", "graduating", "graduate"),
  member("2", "graduating"),
  member("3", "continuing"),
  member("4", "continuing", "leave", { after_leaving: "withdraw" }),
  member("5", "review"),
  member("6", null, "leave", { after_leaving: "obog" }),
];
const ids = (list) => list.map((m) => m.discord_id);

test("区分と回答で絞り込む", () => {
  assert.deepEqual(ids(filterYearEnd(members, { kind: "all", answer: "all" })).length, 6);
  assert.deepEqual(ids(filterYearEnd(members, { kind: "graduating", answer: "none" })), ["2"]);
  assert.deepEqual(ids(filterYearEnd(members, { kind: "all", answer: "leave" })), ["4", "6"]);
  const waiting = [...members, member("7", "graduating", "graduate_school", { needs_new_student_number: true })];
  assert.deepEqual(ids(filterYearEnd(waiting, { kind: "all", answer: "needs_number" })), ["7"]);
});

test("人数を数える", () => {
  assert.deepEqual(countYearEnd(members), { graduating: 2, unanswered: 1, notified: 2, review: 1 });
});

test("学年と会員種別の表示", () => {
  assert.equal(gradeLabel(members[0]), "学部 4 年");
  assert.equal(gradeLabel({ ...members[0], student_number: "2A126001", grade: 1 }), "1 年");
  assert.equal(gradeLabel({ ...members[0], student_number: null, grade: null }), "");
  assert.equal(membershipLabel({ ...members[0], membership_types: ["admin", "member"] }), "会員");
  assert.equal(membershipLabel({ ...members[0], membership_types: [] }), "なし");
});

test("始められない理由ごとに文言を変える", () => {
  const codes = ["not_in_season", "invalid_closing_date", "already_started", "discord_not_configured", "unexpected", null];
  assert.equal(new Set(codes.map(startErrorMessage)).size, 5);
});

test("投稿できない理由ごとに文言を変える", () => {
  const codes = ["already_posting", "closed", "discord_not_configured", "unexpected", null];
  assert.equal(new Set(codes.map(postErrorMessage)).size, 4);
});

test("一括反映で行うことを表示し、人数を数える", () => {
  const list = ["obog", "grade_up", "grade_up", "keep", "manual", "applied", null].map((action) => ({ ...members[0], grade: 3, action }));
  assert.deepEqual(list.map(actionLabel), [
    "OB/OG に変更",
    "3 年 → 4 年",
    "3 年 → 4 年",
    "変更しない",
    "管理者が確認",
    "反映済み",
    "—",
  ]);
  assert.deepEqual(countActions(list), { obog: 1, grade_up: 2, keep: 1, manual: 1, applied: 1 });
});

test("会員種別が重なっている人の名前を、反映できない理由に出す", () => {
  assert.match(applyErrorMessage("membership_assignment_invalid", "見本 太郎"), /^見本 太郎 さんに、/);
  assert.match(applyErrorMessage("membership_assignment_invalid"), /^一部の人に、/);
});

test("反映できない理由ごとに文言を変える", () => {
  const codes = ["plan_changed", "still_open", "obog_role_not_configured", "unexpected", null];
  assert.equal(new Set(codes.map((code) => applyErrorMessage(code))).size, 4);
});

test("Discord への送信の失敗は、実行中・結果不明・失敗で文言を分ける（#180）", () => {
  assert.match(yearEndPushErrorMessage("in_progress"), /別の反映を実行しているため、Discord へ送信しませんでした/);
  assert.match(yearEndPushErrorMessage("unknown"), /変更が続いている可能性がある/);
  assert.match(yearEndPushErrorMessage(undefined), /変更に失敗しました/);
  for (const pending of ["in_progress", "unknown", undefined]) {
    assert.match(yearEndPushErrorMessage(pending), /「Discord に反映し直す」を押してください/);
  }
});
