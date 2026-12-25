import assert from "node:assert/strict";
import { test } from "node:test";
import { errorCode, inviteErrorMessage } from "../../../lib/subAccountMessages.ts";
import { buildInviteUrl, tokenFromHash } from "./inviteLink.ts";

test("招待リンクのトークンは # の後ろに置き、取り出すと元に戻る", () => {
  const url = new URL(buildInviteUrl("https://auth.example.com", "a-b_c+/="));
  assert.equal(url.pathname, "/sub-account");
  assert.equal(url.search, "");
  assert.equal(tokenFromHash(url.hash), "a-b_c+/=");
});

test("トークンがなければ null を返す", () => {
  for (const hash of ["", "#", "#token=", "#other=1"]) assert.equal(tokenFromHash(hash), null, hash);
});

test("エラーの code を取り出す。形が違えば null を返す", () => {
  assert.equal(errorCode({ detail: { code: "invite_used", message: "x" } }), "invite_used");
  for (const body of [null, {}, { detail: "Not Found" }, { detail: null }, { detail: [{ msg: "x" }] }]) {
    assert.equal(errorCode(body), null);
  }
});

test("code ごとの文言を返し、知らない code はステータスの文言にする", () => {
  assert.match(inviteErrorMessage(410, "invite_expired"), /期限が切れています/);
  assert.match(inviteErrorMessage(429, null), /回数が上限/);
  assert.equal(inviteErrorMessage(500, "unknown"), inviteErrorMessage(500, null));
});
