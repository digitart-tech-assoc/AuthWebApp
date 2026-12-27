import assert from "node:assert/strict";
import test from "node:test";
import { gradeOptions } from "./grade.ts";

test("課程に合わせて選べる学年を変える", () => {
  assert.deepEqual(gradeOptions("1A126001"), [1, 2, 3, 4]);
  assert.deepEqual(gradeOptions("3A126001"), [1, 2]);
  assert.deepEqual(gradeOptions("4A126001"), [1, 2, 3]);
});

test("課程が分からない学生番号では 1〜4 年を選べる", () => {
  for (const number of ["", "A1234567", "1234567", "S1234567", "2A126001"]) {
    assert.deepEqual(gradeOptions(number), [1, 2, 3, 4], number);
  }
});
