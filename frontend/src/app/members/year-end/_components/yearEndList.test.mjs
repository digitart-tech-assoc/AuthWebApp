import assert from "node:assert/strict";
import { test } from "node:test";
import { answerLabel, countYearEnd, filterYearEnd, gradeLabel, membershipLabel, postErrorMessage, startErrorMessage } from "./yearEndList.ts";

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
});

test("卒業の対象の未回答と、進級の人の届け出なしを区別する", () => {
  assert.deepEqual(members.map(answerLabel), [
    "卒業して抜ける",
    "未回答",
    "届け出なし",
    "退学・転出（退会する）",
    "未回答",
    "退学・転出（OB/OG として残る）",
  ]);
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
