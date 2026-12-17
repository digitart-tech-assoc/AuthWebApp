import assert from "node:assert/strict";
import { test } from "node:test";
import {
  PROVISIONAL_QUESTIONS,
  SURVEY_VERSION,
  buildProvisionalSurveyMetadata,
  emptyProvisionalSurvey,
  hasMissingOther,
} from "./provisionalSurvey.ts";

const NULL_ANSWERS = {
  circle_search_channels: null,
  circle_search_other: null,
  digitart_first_channel: null,
  digitart_first_channel_other: null,
  join_reasons: null,
  join_reasons_other: null,
  interested_fields: null,
  interested_fields_other: null,
};

test("Q1 と Q2 は共通の 5 つを同じ文言・同じ順で持つ", () => {
  const q1 = PROVISIONAL_QUESTIONS.circle_search_channels.options;
  const q2 = PROVISIONAL_QUESTIONS.digitart_first_channel.options;
  assert.deepEqual(q1.slice(0, 5), q2.slice(0, 5));
});

test("どの設問も「その他」を含めて 7 択以内", () => {
  for (const question of Object.values(PROVISIONAL_QUESTIONS)) {
    assert.ok(question.options.length <= 7, question.title);
    assert.equal(question.options.at(-1), "その他", question.title);
  }
});

test("回答せずに進んだときは skipped: true で、回答はすべて null", () => {
  const draft = emptyProvisionalSurvey();
  draft.join_reasons.choices = ["実際に作品を作れそう"];
  assert.deepEqual(buildProvisionalSurveyMetadata(draft, true), { version: SURVEY_VERSION, skipped: true, ...NULL_ANSWERS });
});

test("答えなかった設問は null、答えた設問だけ値が入る", () => {
  const draft = emptyProvisionalSurvey();
  draft.digitart_first_channel.choices = ["先輩・友人からの紹介"];
  draft.interested_fields.choices = ["ゲーム開発", "AI・データサイエンス"];
  assert.deepEqual(buildProvisionalSurveyMetadata(draft, false), {
    version: SURVEY_VERSION,
    skipped: false,
    ...NULL_ANSWERS,
    digitart_first_channel: "先輩・友人からの紹介",
    interested_fields: ["ゲーム開発", "AI・データサイエンス"],
  });
});

test("「その他」の記入は、選んでいるときだけ前後の空白を除いて送る", () => {
  const draft = emptyProvisionalSurvey();
  draft.circle_search_channels = { choices: ["その他"], other: "  学内の掲示  " };
  draft.join_reasons = { choices: ["実際に作品を作れそう"], other: "外した後の記入" };
  const survey = buildProvisionalSurveyMetadata(draft, false);
  assert.equal(survey.circle_search_other, "学内の掲示");
  assert.equal(survey.join_reasons_other, null);
});

test("「その他」を選んだのに未記入なら hasMissingOther が true", () => {
  const draft = emptyProvisionalSurvey();
  assert.equal(hasMissingOther(draft), false);
  draft.digitart_first_channel = { choices: ["その他"], other: " " };
  assert.equal(hasMissingOther(draft), true);
  draft.digitart_first_channel.other = "大学の授業";
  assert.equal(hasMissingOther(draft), false);
});
