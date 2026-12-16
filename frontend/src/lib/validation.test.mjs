import assert from "node:assert/strict";
import { test } from "node:test";
import { ALL_DEPARTMENTS, filterDepartments } from "./validation.ts";

test("空の入力ではすべての学部学科を返す", () => {
  assert.deepEqual(filterDepartments(""), ALL_DEPARTMENTS);
  assert.deepEqual(filterDepartments(" 　"), ALL_DEPARTMENTS);
});

test("入力した文字を含む学部学科だけに絞り込む", () => {
  const result = filterDepartments("理工学部");
  assert.equal(result.length, 7);
  assert.ok(result.every((department) => department.startsWith("理工学部 ")));
});

test("空白（全角を含む）で区切った語をすべて含むものに絞り込む", () => {
  assert.deepEqual(filterDepartments("理工学部　情報"), ["理工学部 情報テクノロジー学科"]);
});

test("全角・半角と大文字・小文字の違いを無視する", () => {
  assert.deepEqual(filterDepartments("ｍｂａ"), ["国際マネジメント研究科 国際マネジメント専攻（MBA）"]);
});

test("一致しない入力では空の配列を返す", () => {
  assert.deepEqual(filterDepartments("存在しない学部"), []);
});
