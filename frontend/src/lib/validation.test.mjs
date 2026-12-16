import assert from "node:assert/strict";
import { test } from "node:test";
import { ALL_DEPARTMENTS, filterDepartments, getDepartmentReadings } from "./validation.ts";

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

test("ひらがなは学部名・学科名の読みの先頭に一致するものに絞り込む", () => {
  assert.deepEqual(filterDepartments("じょうほう"), ["理工学部 情報テクノロジー学科"]);
  assert.deepEqual(filterDepartments("りこうがくぶ"), filterDepartments("理工学部"));
  // 読みの途中だけに一致するものは含めない
  assert.ok(!filterDepartments("けいざい").some((department) => department.startsWith("国際政治経済学")));
});

test("ひらがなも空白で区切れて、漢字と組み合わせられる", () => {
  const expected = ["理工学部 情報テクノロジー学科"];
  assert.deepEqual(filterDepartments("りこう　じょうほう"), expected);
  assert.deepEqual(filterDepartments("理工 じょうほう"), expected);
  assert.deepEqual(filterDepartments("りこうがくぶじょうほう"), expected);
});

test("読みではカタカナと、「がっか」「がくか」の違いを無視する", () => {
  const expected = ["文学部 史学科"];
  assert.deepEqual(filterDepartments("しがっか"), expected);
  assert.deepEqual(filterDepartments("しがくか"), expected);
  assert.deepEqual(filterDepartments("シガッカ"), expected);
});

test("ローマ字入力の途中でも候補を保つ", () => {
  assert.deepEqual(filterDepartments("じょうほｕ"), filterDepartments("じょうほ"));
  assert.deepEqual(filterDepartments("りｋ"), filterDepartments("り"));
  assert.notEqual(filterDepartments("り").length, 0);
});

test("すべての学部学科に読みがある", () => {
  for (const department of ALL_DEPARTMENTS) {
    for (const reading of getDepartmentReadings(department)) {
      assert.match(reading, /^[ぁ-ゖーa-z.,]+$/, department);
    }
  }
});

test("一致しない入力では空の配列を返す", () => {
  assert.deepEqual(filterDepartments("存在しない学部"), []);
});
