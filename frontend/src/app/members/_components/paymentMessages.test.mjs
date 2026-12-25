import assert from "node:assert/strict";
import { test } from "node:test";
import { cancelErrorMessage, registerErrorMessage } from "./paymentMessages.ts";

test("エラーの種類ごとに文言を変え、知らない種類は共通の文言にする", () => {
  const unknown = cancelErrorMessage(null);
  assert.equal(cancelErrorMessage("unexpected"), unknown);
  const known = ["not_recorded", "not_recorder", "already_joined"].map(cancelErrorMessage);
  assert.equal(new Set([...known, unknown]).size, 4);
  assert.notEqual(registerErrorMessage("already_recorded"), registerErrorMessage(null));
});
