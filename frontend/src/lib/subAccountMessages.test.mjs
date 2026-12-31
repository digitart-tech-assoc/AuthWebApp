import assert from "node:assert/strict";
import { test } from "node:test";
import { SESSION_EXPIRED, inviteErrorAction } from "./subAccountMessages.ts";

test("エラーの種類ごとに、次にできる操作を決める", () => {
  assert.equal(inviteErrorAction("self_invite"), "switch-guide");
  assert.equal(inviteErrorAction("already_member"), "switch");
  assert.equal(inviteErrorAction("already_sub_account"), "switch");
  assert.equal(inviteErrorAction("has_member_records"), "switch");
  assert.equal(inviteErrorAction(SESSION_EXPIRED), "login");
  assert.equal(inviteErrorAction(null), "retry");
});

test("やり直しても変わらないエラーでは、操作を出さない", () => {
  for (const code of ["issuer_not_eligible", "limit_reached", "invite_not_found", "invite_used", "invite_expired"]) {
    assert.equal(inviteErrorAction(code), null);
  }
});
