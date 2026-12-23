import assert from "node:assert/strict";
import { test } from "node:test";
import { applyInput as applyInputAt, distributeDigits } from "./otpDigits.ts";

/** カーソル位置を省くと、入力した文字の後ろ（末尾）にあるものとする */
const applyInput = (values, idx, text, caret = text.length) => applyInputAt(values, idx, text, caret);

const slots = (text) => Array.from({ length: 6 }, (_, i) => (text[i] ?? "").trim());
const EMPTY = slots("");

test("1 桁ずつの入力は、その枠だけに入れて次の枠へ移る", () => {
  assert.deepEqual(applyInput(EMPTY, 0, "1"), { values: slots("1"), focus: 1 });
  assert.deepEqual(applyInput(slots("12345"), 5, "6"), { values: slots("123456"), focus: 5 });
});

test("6 桁がまとめて届いたら、どの枠でも先頭から埋める", () => {
  assert.deepEqual(applyInput(EMPTY, 0, "123456"), { values: slots("123456"), focus: 5 });
  assert.deepEqual(applyInput(slots("99"), 2, "123456"), { values: slots("123456"), focus: 5 });
  assert.deepEqual(applyInput(EMPTY, 0, "123 456"), { values: slots("123456"), focus: 5 });
});

test("6 桁に足りなければ、入力した枠から埋める", () => {
  assert.deepEqual(applyInput(slots("12"), 2, "34"), { values: slots("1234"), focus: 4 });
  // 最後の枠を超えた分は捨てる
  assert.deepEqual(applyInput(slots("1234"), 4, "567"), { values: slots("123456"), focus: 5 });
});

test("埋まっている枠に 1 桁入力したら、その枠だけを置き換える", () => {
  // カーソルが元の数字の後ろにある場合と、前にある場合
  assert.deepEqual(applyInput(slots("123456"), 1, "29"), { values: slots("193456"), focus: 2 });
  assert.deepEqual(applyInput(slots("123456"), 1, "92", 1), { values: slots("193456"), focus: 2 });
  assert.deepEqual(applyInput(slots("123456"), 1, "22"), { values: slots("123456"), focus: 2 });
});

test("埋まっている枠に 6 桁が届いたら、元の数字を除いて先頭から埋める", () => {
  assert.deepEqual(applyInput(slots("9"), 0, "9123456"), { values: slots("123456"), focus: 5 });
  assert.deepEqual(applyInput(slots("9"), 0, "1234569", 6), { values: slots("123456"), focus: 5 });
  // 枠の値ごと置き換わった場合。コードの先頭が元の数字と同じでも削らない
  assert.deepEqual(applyInput(slots("1"), 0, "123456"), { values: slots("123456"), focus: 5 });
});

test("消したときや数字以外のときは枠を空にし、フォーカスを移さない", () => {
  assert.deepEqual(applyInput(slots("123"), 1, ""), { values: ["1", "", "3", "", "", ""], focus: null });
  assert.deepEqual(applyInput(EMPTY, 0, "a"), { values: EMPTY, focus: null });
});

test("貼り付けに数字がなければ何も変えない", () => {
  assert.equal(distributeDigits(slots("12"), 0, "abc"), null);
  assert.deepEqual(distributeDigits(EMPTY, 3, "code: 123456"), { values: slots("123456"), focus: 5 });
});

test("元の数字とコードの数字が同じでも、コードの側を削らない", () => {
  // コードの先頭と同じ数字の、前・後ろに入った場合
  assert.deepEqual(applyInput(slots("1"), 0, "1234561", 6), { values: slots("123456"), focus: 5 });
  assert.deepEqual(applyInput(slots("1"), 0, "1123456"), { values: slots("123456"), focus: 5 });
  // コードの末尾と同じ数字の、前・後ろに入った場合
  assert.deepEqual(applyInput(slots("6"), 0, "1234566", 6), { values: slots("123456"), focus: 5 });
  assert.deepEqual(applyInput(slots("6"), 0, "6123456"), { values: slots("123456"), focus: 5 });
  // カーソル位置を取得できない場合は末尾とみなす
  assert.deepEqual(applyInput(slots("1"), 0, "1123456", null), { values: slots("123456"), focus: 5 });
});
