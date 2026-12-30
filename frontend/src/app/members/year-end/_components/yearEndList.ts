// 役割: 進級・卒業の確認の一覧の表示と絞り込み

import type { YearEndAnswer, YearEndKind, YearEndMember } from "@/actions/yearEnd";

export const KIND_LABELS: Record<YearEndKind, string> = {
  graduating: "卒業の対象",
  continuing: "進級",
  review: "要確認",
};

export const ANSWER_LABELS: Record<YearEndAnswer, string> = {
  graduate: "卒業して抜ける",
  graduate_school: "本学の大学院に進学",
  stay: "留年・休学",
  leave: "退学・転出",
  other: "その他",
};

export type YearEndFilters = {
  kind: "all" | YearEndKind;
  /** none は未回答 */
  answer: "all" | "none" | YearEndAnswer;
};

/** 届け出がないことが「進級」を意味する人の未回答は、未回答と呼ばない */
export function answerLabel(member: YearEndMember): string {
  if (member.answer === "leave") {
    return `${ANSWER_LABELS.leave}（${member.after_leaving === "obog" ? "OB/OG として残る" : "退会する"}）`;
  }
  if (member.answer) return ANSWER_LABELS[member.answer];
  return member.kind === "continuing" ? "届け出なし" : "未回答";
}

const COURSE_LABELS: Record<string, string> = { "1": "学部", "3": "修士", "4": "博士" };

/** 「学部 4 年」のような学年。課程が分からないときは「4 年」、学年がないときは空文字 */
export function gradeLabel(member: Pick<YearEndMember, "grade" | "student_number">): string {
  if (member.grade === null) return "";
  return `${COURSE_LABELS[member.student_number?.[0] ?? ""] ?? ""} ${member.grade} 年`.trim();
}

const MEMBERSHIP_LABELS: Record<string, string> = { member: "会員", obog: "OB/OG", sub_user: "サブアカウント", pre_member: "仮入会" };

/** 今の会員種別。退会した人は「なし」 */
export function membershipLabel(member: YearEndMember): string {
  return member.membership_types.flatMap((type) => MEMBERSHIP_LABELS[type] ?? []).join("・") || "なし";
}

export function filterYearEnd(members: YearEndMember[], { kind, answer }: YearEndFilters): YearEndMember[] {
  return members.filter(
    (member) => (kind === "all" || member.kind === kind) && (answer === "all" || (member.answer ?? "none") === answer),
  );
}

export function countYearEnd(members: YearEndMember[]) {
  const graduating = members.filter((member) => member.kind === "graduating");
  return {
    graduating: graduating.length,
    unanswered: graduating.filter((member) => member.answer === null).length,
    notified: members.filter((member) => member.kind !== "graduating" && member.answer !== null).length,
    review: members.filter((member) => member.kind === "review").length,
  };
}

const START_ERRORS: Record<string, string> = {
  not_in_season: "確認を始められるのは 2 月と 3 月だけです。",
  invalid_closing_date: "締め切りは、今日から 4 月 30 日までの日付にしてください。",
  already_started: "この年度の確認は、すでに始まっています。画面を読み込み直してください。",
  discord_not_configured: "Discord への投稿に必要な設定が足りないため、確認を始められません。システムの担当者に連絡してください。",
};

const POST_ERRORS: Record<string, string> = {
  already_posting: "Discord に投稿しています。5 分ほど待ってから、もう一度お試しください。",
  closed: "受付が終了したため、投稿できません。",
  discord_not_configured: "Discord への投稿に必要な設定が足りません。システムの担当者に連絡してください。",
};

export function postErrorMessage(code: string | null): string {
  return (code && POST_ERRORS[code]) || "Discord に投稿できませんでした。時間をおいて再度お試しください。";
}

export function startErrorMessage(code: string | null): string {
  return (code && START_ERRORS[code]) || "確認を始められませんでした。時間をおいて再度お試しください。";
}
