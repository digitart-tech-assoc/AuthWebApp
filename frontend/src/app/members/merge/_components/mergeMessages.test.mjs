import assert from "node:assert/strict";
import { test } from "node:test";
import { accountName, blockerMessage, differs, discordLabel, membershipLabel, mergeErrorMessage, recordLabels, serverLabel } from "./mergeMessages.ts";

const account = (values = {}) => ({
  discord_id: "1", username: "sample", display_name: "見本", name: "見本 太郎", student_number: null, membership_types: [], ...values,
});

test("氏名がなければ Discord 名で示す", () => {
  assert.equal(accountName(account()), "見本 太郎");
  assert.equal(accountName(account({ name: null })), "見本");
  assert.equal(accountName(account({ name: null, display_name: null })), "sample");
  assert.match(accountName(account({ name: null, display_name: null, username: null })), /取得できない/);
});

test("Discord 名は、表示名とユーザー名が違うときだけ両方を出す", () => {
  assert.equal(discordLabel(account()), "見本（sample）");
  assert.equal(discordLabel(account({ display_name: "sample" })), "sample");
  assert.equal(discordLabel(account({ username: null, display_name: null })), "—");
});

test("会員種別とサーバーの状態を示す", () => {
  assert.equal(membershipLabel(["member"]), "会員");
  assert.equal(membershipLabel([]), "なし");
  assert.equal(serverLabel({ account_type: "main", in_server: true }), "サーバーに参加中");
  assert.equal(serverLabel({ account_type: "main", in_server: false }), "サーバーにいない");
  assert.equal(serverLabel({ account_type: "former", in_server: true }), "統合済みの前のアカウント");
});

test("中止になる理由ごとに、次にすることを示す", () => {
  const codes = [
    "same_account", "old_not_found", "old_in_server", "new_not_in_server", "sub_account", "already_merged", "new_is_former",
    "both_have_profile", "membership_conflict", "sub_account_limit", "role_not_configured", "survey_overlap", "year_end_overlap", "plan_changed",
  ];
  assert.equal(new Set([...codes, "unknown"].map((code) => blockerMessage(code))).size, codes.length + 1);
});

test("結果が分からないときは、確認と実行で案内を変える", () => {
  assert.match(mergeErrorMessage("merge", "plan_changed"), /もう一度、内容を確認/);
  assert.match(mergeErrorMessage("merge", null), /すでに統合されていないか/);
  assert.match(mergeErrorMessage("preview", null), /時間をおいて/);
});

test("引き継ぐ記録は、あるものだけを出す", () => {
  const records = { profile: 1, payments: 2, sub_accounts: 0, join_requests: 0, survey_responses: 0, year_end_responses: 1 };
  assert.deepEqual(recordLabels(records), ["学生情報", "入会費の支払い 2 件", "進級・卒業の回答"]);
});

test("両方にあって値が違うときだけ知らせる。空白と全角・半角の違いは無視する", () => {
  assert.equal(differs("見本 太郎", "見本　太郎"), false);
  assert.equal(differs("1A125001", "１ａ１２５００１"), false);
  assert.equal(differs("見本 太郎", null), false);
  assert.equal(differs("見本 太郎", "見本 花子"), true);
});
