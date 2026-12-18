// 役割: 本入会アンケート（版 2027-v1）の設問の定義と、POST /api/v1/survey に送る回答の組み立て（#310）
// 選択肢の文言を変えるときは版（MEMBER_SURVEY_VERSION）を上げ、Backend の app/services/member_survey.py も同じ内容に直す

import type { SelectionRule } from "./surveySelection";

export const MEMBER_SURVEY_VERSION = "2027-v1";
export const FEEDBACK_MAX_LENGTH = 1000;

const OTHER = "その他";

/** 本入会の選択式の設問。番号は表示する設問だけで振るため、title には付けない */
export const MEMBER_QUESTIONS = {
  decision_reasons: {
    title: "本入会を決めた理由",
    description: "本入会を決めた理由は何ですか？",
    options: [
      "体験会・講座が楽しかった／学べた",
      "先輩やメンバーの雰囲気が良かった",
      "作りたいもの・学びたい分野に合った",
      "同じ学部・興味の仲間がいた",
      "活動ペースや場所が通いやすかった",
      "運営・立ち上げに関わってみたくなった",
      OTHER,
    ],
    rule: { mode: "multiple", max: 2 } as SelectionRule,
  },
  motivations: {
    title: "活動目的",
    description: "当サークルに参加する主な目的は何ですか？",
    // 2026 年度と同じ文言（年度をまたいで比べるため）
    options: [
      "スキルアップ・学習",
      "同じ興味を持つメンバーとの交流",
      "プロジェクト・作品制作",
      "将来のキャリアに活かしたい",
      "趣味として楽しみたい",
      OTHER,
    ],
    rule: { mode: "multiple" } as SelectionRule,
  },
  engagement_preference: {
    title: "今後の関わり方",
    description: "今後の関わり方の希望を教えてください（集計にだけ使い、個別にご連絡することはありません）。",
    options: [
      "企画や運営（青山支部の立ち上げ等）にも関わりたい",
      "チーム制作のリーダーや発表に挑戦したい",
      "まずは自分のペースで学習・制作したい",
      "まだわからない",
    ],
    rule: { mode: "single" } as SelectionRule,
  },
} as const;

/**
 * 仮入会のアンケートと照合できなかった人にだけ表示する補完の設問。
 * 仮入会と同じキーにし、選択肢は provisionalSurvey.ts の PROVISIONAL_QUESTIONS をそのまま使う
 */
export const SUPPLEMENTARY_KEYS = ["circle_search_channels", "digitart_first_channel"] as const;

export const FEEDBACK_QUESTION = {
  title: "分かりにくかった点・要望",
  description: "入会までの案内やイベントで、分かりにくかった点や要望があれば教えてください。",
} as const;

export type MemberChoiceKey = keyof typeof MEMBER_QUESTIONS | (typeof SUPPLEMENTARY_KEYS)[number];

/** 表示する順の選択式の設問のキー。補完の設問は needsChannelQuestions が true のときだけ */
export function visibleChoiceKeys(needsChannelQuestions: boolean): MemberChoiceKey[] {
  const main = Object.keys(MEMBER_QUESTIONS) as (keyof typeof MEMBER_QUESTIONS)[];
  return needsChannelQuestions ? [...main, ...SUPPLEMENTARY_KEYS] : main;
}

/** 画面で入力中の回答。choices は選んだ選択肢（単一選択の設問も配列で持つ）、other は「その他」の記入 */
export type MemberSurveyDraft = {
  choices: Record<MemberChoiceKey, { choices: string[]; other: string }>;
  feedback: string;
};

export function emptyMemberSurvey(): MemberSurveyDraft {
  const blank = () => ({ choices: [] as string[], other: "" });
  return {
    choices: {
      decision_reasons: blank(),
      motivations: blank(),
      engagement_preference: blank(),
      circle_search_channels: blank(),
      digitart_first_channel: blank(),
    },
    feedback: "",
  };
}

/** POST /api/v1/survey の answers。答えなかった設問は null */
export type MemberSurveyAnswers = {
  decision_reasons: string[] | null;
  decision_reasons_other: string | null;
  motivations: string[] | null;
  motivations_other: string | null;
  engagement_preference: string | null;
  circle_search_channels: string[] | null;
  circle_search_other: string | null;
  digitart_first_channel: string | null;
  digitart_first_channel_other: string | null;
  feedback: string | null;
};

/** 表示している設問で「その他」を選んだのに未記入のものがあるとき true */
export function hasMissingOther(draft: MemberSurveyDraft, visible: readonly MemberChoiceKey[]): boolean {
  return visible.some((key) => draft.choices[key].choices.includes(OTHER) && draft.choices[key].other.trim() === "");
}

/** 回答を API に送る形にする。表示していない設問は答えていないものとして送る */
export function buildMemberSurveyAnswers(draft: MemberSurveyDraft, visible: readonly MemberChoiceKey[]): MemberSurveyAnswers {
  const shown = (key: MemberChoiceKey) => (visible.includes(key) ? draft.choices[key].choices : []);
  const multiple = (key: MemberChoiceKey) => (shown(key).length > 0 ? [...shown(key)] : null);
  const single = (key: MemberChoiceKey) => shown(key)[0] ?? null;
  // 「その他」を外した後に残った記入は送らない
  const other = (key: MemberChoiceKey) =>
    shown(key).includes(OTHER) && draft.choices[key].other.trim() !== "" ? draft.choices[key].other.trim() : null;
  const feedback = draft.feedback.trim();

  return {
    decision_reasons: multiple("decision_reasons"),
    decision_reasons_other: other("decision_reasons"),
    motivations: multiple("motivations"),
    motivations_other: other("motivations"),
    engagement_preference: single("engagement_preference"),
    circle_search_channels: multiple("circle_search_channels"),
    circle_search_other: other("circle_search_channels"),
    digitart_first_channel: single("digitart_first_channel"),
    digitart_first_channel_other: other("digitart_first_channel"),
    feedback: feedback === "" ? null : feedback,
  };
}
