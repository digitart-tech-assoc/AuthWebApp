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

test("物理科学科は正式名と読みで見つかる", () => {
  const expected = ["理工学部 物理科学科"];
  assert.deepEqual(filterDepartments("物理科学"), expected);
  assert.deepEqual(filterDepartments("ぶつりかがっか"), expected);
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

test("ローマ字（全角・半角）を読みの先頭と比べて絞り込む", () => {
  const expected = ["理工学部 情報テクノロジー学科"];
  assert.deepEqual(filterDepartments("ｊｏｕｈｏｕ"), expected);
  assert.deepEqual(filterDepartments("ＪＯＵＨＯＵ"), expected);
  assert.deepEqual(filterDepartments("jouhou"), expected);
  assert.deepEqual(filterDepartments("ｒｉｋｏｕ　ｊｏｕｈｏｕ"), expected);
  assert.deepEqual(filterDepartments("ｒｉｋｏｕ"), filterDepartments("りこう"));
});

test("ローマ字の綴りの違いを無視する", () => {
  for (const query of ["shakaijouhou", "syakaizyouhou", "shakaijyouhou"]) {
    assert.deepEqual(filterDepartments(query), filterDepartments("しゃかいじょうほう"), query);
  }
  for (const query of ["shigakka", "sigakka", "shigakuka"]) {
    assert.deepEqual(filterDepartments(query), ["文学部 史学科"], query);
  }
  for (const query of ["ma-kethingu", "ma-ketexingu"]) {
    assert.deepEqual(filterDepartments(query), ["経営学部 マーケティング学科"], query);
  }
  for (const query of ["shinrigakka", "sinnrigakka"]) {
    assert.deepEqual(filterDepartments(query), ["教育人間科学部 心理学科"], query);
  }
});

test("日本語入力の変換途中（かなと全角英字の混在）でも絞り込む", () => {
  const typing = ["ｊ", "じ", "じょ", "じょう", "じょうｈ", "じょうほ", "じょうほう"];
  for (const query of typing) {
    assert.ok(filterDepartments(query).includes("理工学部 情報テクノロジー学科"), query);
  }
  for (const query of ["ｓ", "ｓｈ", "し", "しｇ", "しが", "しがｋ", "しがっｋ", "しがっか"]) {
    assert.ok(filterDepartments(query).includes("文学部 史学科"), query);
  }
  // 続きが読みに合わないものは除く
  assert.deepEqual(filterDepartments("じょうｋ"), []);
});

test("読みのどの位置でも、次の文字をローマ字で打ち始められる", () => {
  const letters = [..."abcdefghijklmnopqrstuvwxyz-.,"];
  for (const department of ALL_DEPARTMENTS) {
    for (const reading of getDepartmentReadings(department)) {
      for (let length = 0; length < reading.length; length += 1) {
        const typed = reading.slice(0, length);
        assert.ok(
          letters.some((letter) => filterDepartments(typed + letter, [department]).length === 1),
          `${reading} の ${length + 1} 文字目`,
        );
      }
    }
  }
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
