import assert from "node:assert/strict";
import { test } from "node:test";
import { NOT_CONFIGURED, NOT_CONFIGURED_MESSAGE, SESSION_EXPIRED, inviteErrorAction, inviteErrorMessage } from "./subAccountMessages.ts";

test("エラーの種類ごとに、次にできる操作を決める", () => {
  assert.equal(inviteErrorAction("self_invite"), "switch-guide");
  assert.equal(inviteErrorAction("already_member"), "switch");
  assert.equal(inviteErrorAction("already_sub_account"), "switch");
  assert.equal(inviteErrorAction("has_member_records"), "switch");
  assert.equal(inviteErrorAction(SESSION_EXPIRED), "login");
  assert.equal(inviteErrorAction(null), "retry");
});

test("やり直しても変わらないエラーでは、操作を出さない", () => {
  for (const code of ["issuer_not_eligible", "limit_reached", "invite_not_found", "invite_used", "invite_expired", NOT_CONFIGURED]) {
    assert.equal(inviteErrorAction(code), null);
  }
});

test("設定が足りないときは、管理者への連絡を案内する", () => {
  assert.equal(inviteErrorMessage(503, NOT_CONFIGURED), NOT_CONFIGURED_MESSAGE);
  assert.match(NOT_CONFIGURED_MESSAGE, /管理者に連絡/);
  assert.notEqual(inviteErrorMessage(503, null), NOT_CONFIGURED_MESSAGE);
});
