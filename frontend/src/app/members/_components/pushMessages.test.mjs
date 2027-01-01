import assert from "node:assert/strict";
import { test } from "node:test";
import { pushErrorMessage } from "./pushMessages.ts";

test("Discord への送信の失敗は、実行中・結果不明・失敗で文言を分ける（#180）", () => {
  assert.match(pushErrorMessage("in_progress"), /別の反映を実行しているため、Discord へ送信しませんでした/);
  assert.match(pushErrorMessage("unknown"), /変更が続いている可能性がある/);
  assert.match(pushErrorMessage(undefined), /変更に失敗しました/);
  for (const pending of ["in_progress", "unknown", undefined]) {
    assert.match(pushErrorMessage(pending), /「Discord に反映し直す」を押してください/);
  }
});
