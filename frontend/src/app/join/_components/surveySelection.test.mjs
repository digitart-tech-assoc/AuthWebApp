import assert from "node:assert/strict";
import { test } from "node:test";
import { isChoiceDisabled, selectionLabel, toggleChoice } from "./surveySelection.ts";

const single = { mode: "single" };
const multiple = { mode: "multiple" };
const maxTwo = { mode: "multiple", max: 2 };
const withExclusive = { mode: "multiple", exclusive: ["まだ決めていない"] };
const maxTwoWithExclusive = { mode: "multiple", max: 2, exclusive: ["まだ決めていない"] };

test("単一選択では、選んだものだけになる", () => {
  assert.deepEqual(toggleChoice([], "A", single), ["A"]);
  assert.deepEqual(toggleChoice(["A"], "B", single), ["B"]);
  assert.deepEqual(toggleChoice(["A"], "A", single), ["A"]);
});

test("複数選択では、選ぶと加わり、もう一度選ぶと外れる", () => {
  assert.deepEqual(toggleChoice([], "A", multiple), ["A"]);
  assert.deepEqual(toggleChoice(["A"], "B", multiple), ["A", "B"]);
  assert.deepEqual(toggleChoice(["A", "B"], "A", multiple), ["B"]);
});

test("上限に達したら、それ以上は加わらない", () => {
  assert.deepEqual(toggleChoice(["A", "B"], "C", maxTwo), ["A", "B"]);
  assert.deepEqual(toggleChoice(["A", "B"], "B", maxTwo), ["A"]);
});

test("他と同時に選べない選択肢を選ぶと、それだけになる", () => {
  assert.deepEqual(toggleChoice(["A", "B"], "まだ決めていない", withExclusive), ["まだ決めていない"]);
});

test("他の選択肢を選ぶと、同時に選べない選択肢は外れる", () => {
  assert.deepEqual(toggleChoice(["まだ決めていない"], "A", withExclusive), ["A"]);
});

test("上限と排他を併用しても、排他の選択肢は上限に数えない", () => {
  assert.deepEqual(toggleChoice(["A", "B"], "まだ決めていない", maxTwoWithExclusive), ["まだ決めていない"]);
  assert.deepEqual(toggleChoice(["まだ決めていない"], "A", maxTwoWithExclusive), ["A"]);
});

test("元の配列は変えない", () => {
  const selected = ["A"];
  toggleChoice(selected, "B", multiple);
  toggleChoice(selected, "A", multiple);
  assert.deepEqual(selected, ["A"]);
});

test("上限に達すると、まだ選んでいない選択肢だけ選べなくなる", () => {
  assert.equal(isChoiceDisabled(["A"], "B", maxTwo), false);
  assert.equal(isChoiceDisabled(["A", "B"], "C", maxTwo), true);
  assert.equal(isChoiceDisabled(["A", "B"], "A", maxTwo), false);
  assert.equal(isChoiceDisabled(["A", "B"], "まだ決めていない", maxTwoWithExclusive), false);
  assert.equal(isChoiceDisabled(["A", "B", "C"], "D", multiple), false);
  assert.equal(isChoiceDisabled(["A"], "B", single), false);
});

test("選び方の表示", () => {
  assert.equal(selectionLabel(single), "1つ選択");
  assert.equal(selectionLabel(multiple), "いくつでも");
  assert.equal(selectionLabel(maxTwo), "最大2つまで");
});
