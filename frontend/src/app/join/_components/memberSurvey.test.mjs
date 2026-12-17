import assert from "node:assert/strict";
import { test } from "node:test";
import {
  MEMBER_QUESTIONS,
  MEMBER_SURVEY_VERSION,
  SUPPLEMENTARY_KEYS,
  buildMemberSurveyAnswers,
  emptyMemberSurvey,
  hasMissingOther,
  visibleChoiceKeys,
} from "./memberSurvey.ts";
import { PROVISIONAL_QUESTIONS } from "./provisionalSurvey.ts";

const NULL_ANSWERS = {
  decision_reasons: null,
  decision_reasons_other: null,
  motivations: null,
  motivations_other: null,
  engagement_preference: null,
  circle_search_channels: null,
  circle_search_other: null,
  digitart_first_channel: null,
  digitart_first_channel_other: null,
  feedback: null,
};

const ALL = visibleChoiceKeys(true);
const MAIN = visibleChoiceKeys(false);

test("版は 2027-v1", () => {
  assert.equal(MEMBER_SURVEY_VERSION, "2027-v1");
});

test("補完の設問は照合できなかったときだけ、本入会の設問の後に表示する", () => {
  assert.deepEqual(MAIN, ["decision_reasons", "motivations", "engagement_preference"]);
  assert.deepEqual(ALL, [...MAIN, ...SUPPLEMENTARY_KEYS]);
});

test("補完の設問は仮入会のアンケートと同じキー", () => {
  for (const key of SUPPLEMENTARY_KEYS) assert.ok(key in PROVISIONAL_QUESTIONS, key);
});

test("活動目的は 2026 年度と同じ文言", () => {
  assert.deepEqual(MEMBER_QUESTIONS.motivations.options, [
    "スキルアップ・学習",
    "同じ興味を持つメンバーとの交流",
    "プロジェクト・作品制作",
    "将来のキャリアに活かしたい",
    "趣味として楽しみたい",
    "その他",
  ]);
});

test("何も答えなければすべて null", () => {
  assert.deepEqual(buildMemberSurveyAnswers(emptyMemberSurvey(), ALL), NULL_ANSWERS);
});

test("回答と「その他」の記入を前後の空白を除いて送る", () => {
  const draft = emptyMemberSurvey();
  draft.choices.decision_reasons = { choices: ["同じ学部・興味の仲間がいた", "その他"], other: "  友人に誘われた " };
  draft.choices.engagement_preference = { choices: ["まだわからない"], other: "" };
  draft.choices.digitart_first_channel = { choices: ["他団体のコラボ・紹介"], other: "" };
  draft.feedback = "  案内が\n分かりにくかった  ";
  assert.deepEqual(buildMemberSurveyAnswers(draft, ALL), {
    ...NULL_ANSWERS,
    decision_reasons: ["同じ学部・興味の仲間がいた", "その他"],
    decision_reasons_other: "友人に誘われた",
    engagement_preference: "まだわからない",
    digitart_first_channel: "他団体のコラボ・紹介",
    feedback: "案内が\n分かりにくかった",
  });
});

test("「その他」を外した後に残った記入は送らない", () => {
  const draft = emptyMemberSurvey();
  draft.choices.motivations = { choices: ["スキルアップ・学習"], other: "残った記入" };
  assert.equal(buildMemberSurveyAnswers(draft, ALL).motivations_other, null);
});

test("表示していない補完の設問は、入力が残っていても送らない", () => {
  const draft = emptyMemberSurvey();
  draft.choices.circle_search_channels = { choices: ["その他"], other: "記入" };
  const answers = buildMemberSurveyAnswers(draft, MAIN);
  assert.equal(answers.circle_search_channels, null);
  assert.equal(answers.circle_search_other, null);
  // 表示していない設問の未記入の「その他」は、送信を止めない
  assert.equal(hasMissingOther(draft, MAIN), false);
});

test("表示している設問で「その他」が未記入なら送信できない", () => {
  const draft = emptyMemberSurvey();
  draft.choices.decision_reasons = { choices: ["その他"], other: "  " };
  assert.equal(hasMissingOther(draft, MAIN), true);
});

test("空白だけの要望は null", () => {
  const draft = emptyMemberSurvey();
  draft.feedback = " \n ";
  assert.equal(buildMemberSurveyAnswers(draft, ALL).feedback, null);
});
