// 役割: 仮入会アンケートの設問の定義と、join_requests.metadata.survey に入れる値の組み立て（#309）
// 選択肢の文言を変えるときは版（SURVEY_VERSION）を上げ、Backend の app/services/provisional_survey.py も同じ内容に直す

import type { SelectionRule } from "./surveySelection";

export const SURVEY_VERSION = "2027-v1";

const OTHER = "その他";

/** Q1（探索手段）と Q2（最初に知ったきっかけ）で同じ文言にする選択肢。Q2 ÷ Q1 で比べるため */
const COMMON_CHANNELS = [
  "対面の新歓・ビラ・体験会",
  "サークル公式SNS（X・Instagram）",
  "Web検索・生成AI（ChatGPT等）",
  "大学HP・アプリ・教員・ガイダンス",
  "先輩・友人からの紹介",
] as const;

export const UNDECIDED_FIELD = "まだ決めていない";

export const PROVISIONAL_QUESTIONS = {
  circle_search_channels: {
    title: "1. サークル探しに使ったもの",
    description: "サークルを探すときに、どんな手段を使いましたか？",
    // Digitart はまだ載っていないため、まとめアカウントは Q1 にだけ入れる
    options: [...COMMON_CHANNELS, "サークルまとめアカウント（Instagram等）", OTHER],
    rule: { mode: "multiple" } as SelectionRule,
  },
  digitart_first_channel: {
    title: "2. Digitartを最初に知ったきっかけ",
    description: "Digitartを最初に知ったきっかけは何ですか？",
    options: [...COMMON_CHANNELS, "他団体のコラボ・紹介", OTHER],
    rule: { mode: "single" } as SelectionRule,
  },
  join_reasons: {
    title: "3. 仮入会の決め手",
    description: "仮入会してみようと思った決め手は何ですか？",
    options: [
      "未経験から始められそう",
      "先輩に相談できそう・授業とつながる",
      "実際に作品を作れそう",
      "コード以外（デザイン・企画）でも関われそう",
      "新拠点（青山）の立ち上げに関われそう",
      "就活・キャリアに活かせそう",
      OTHER,
    ],
    rule: { mode: "multiple", max: 2 } as SelectionRule,
  },
  interested_fields: {
    title: "4. 興味のある分野",
    description: "興味のある活動分野は何ですか？",
    options: [
      "ゲーム開発",
      "Webアプリ開発",
      "AI・データサイエンス",
      "3D・デザイン・サウンド",
      "企画・運営・広報",
      UNDECIDED_FIELD,
      OTHER,
    ],
    rule: { mode: "multiple", exclusive: [UNDECIDED_FIELD] } as SelectionRule,
  },
} as const;

export type ProvisionalQuestionKey = keyof typeof PROVISIONAL_QUESTIONS;

/** 画面で入力中の回答。choices は選んだ選択肢（単一選択の設問も配列で持つ）、other は「その他」の記入 */
export type ProvisionalSurveyDraft = Record<ProvisionalQuestionKey, { choices: string[]; other: string }>;

export function emptyProvisionalSurvey(): ProvisionalSurveyDraft {
  return {
    circle_search_channels: { choices: [], other: "" },
    digitart_first_channel: { choices: [], other: "" },
    join_reasons: { choices: [], other: "" },
    interested_fields: { choices: [], other: "" },
  };
}

/** join_requests.metadata.survey に入れる値。答えなかった設問は null */
export type ProvisionalSurveyMetadata = {
  version: string;
  skipped: boolean;
  circle_search_channels: string[] | null;
  circle_search_other: string | null;
  digitart_first_channel: string | null;
  digitart_first_channel_other: string | null;
  join_reasons: string[] | null;
  join_reasons_other: string | null;
  interested_fields: string[] | null;
  interested_fields_other: string | null;
};

/** 「その他」を選んだのに未記入の設問があるとき true */
export function hasMissingOther(draft: ProvisionalSurveyDraft): boolean {
  return Object.values(draft).some(({ choices, other }) => choices.includes(OTHER) && other.trim() === "");
}

function otherText(choices: readonly string[], other: string): string | null {
  // 「その他」を外した後に残った記入は送らない
  return choices.includes(OTHER) && other.trim() !== "" ? other.trim() : null;
}

/** 回答を metadata.survey の形にする。skipped が true なら回答は送らない */
export function buildProvisionalSurveyMetadata(draft: ProvisionalSurveyDraft, skipped: boolean): ProvisionalSurveyMetadata {
  if (skipped) {
    return {
      version: SURVEY_VERSION,
      skipped: true,
      circle_search_channels: null,
      circle_search_other: null,
      digitart_first_channel: null,
      digitart_first_channel_other: null,
      join_reasons: null,
      join_reasons_other: null,
      interested_fields: null,
      interested_fields_other: null,
    };
  }

  const multiple = (key: ProvisionalQuestionKey) => (draft[key].choices.length > 0 ? [...draft[key].choices] : null);
  const other = (key: ProvisionalQuestionKey) => otherText(draft[key].choices, draft[key].other);

  return {
    version: SURVEY_VERSION,
    skipped: false,
    circle_search_channels: multiple("circle_search_channels"),
    circle_search_other: other("circle_search_channels"),
    digitart_first_channel: draft.digitart_first_channel.choices[0] ?? null,
    digitart_first_channel_other: other("digitart_first_channel"),
    join_reasons: multiple("join_reasons"),
    join_reasons_other: other("join_reasons"),
    interested_fields: multiple("interested_fields"),
    interested_fields_other: other("interested_fields"),
  };
}
