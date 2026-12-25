import assert from "node:assert/strict";
import { test } from "node:test";
import { answerLabel, saveErrorMessage } from "./yearEndAnswer.ts";

const label = (answer, after_leaving = null, kind) => answerLabel({ answer, after_leaving, kind });

test("回答の表示名。退学・転出は今後の扱いも示す", () => {
  assert.equal(label("graduate"), "卒業して抜ける");
  assert.equal(label("leave", "withdraw"), "退学・転出（退会する）");
  assert.equal(label("leave", "obog"), "退学・転出（OB/OG として残る）");
});

test("卒業の対象の未回答と、進級の人の届け出なしを区別する", () => {
  assert.equal(label(null, null, "graduating"), "未回答");
  assert.equal(label(null, null, "review"), "未回答");
  assert.equal(label(null, null, "continuing"), "届け出なし");
});

test("保存できない理由ごとに文言を変える", () => {
  assert.equal(new Set(["closed", "not_member", "unexpected", null].map(saveErrorMessage)).size, 3);
});
