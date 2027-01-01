// 役割: 進級・卒業の確認の一覧の表示と絞り込み

import type { YearEndAction, YearEndAnswer, YearEndKind, YearEndMember } from "@/actions/yearEnd";
import type { PushRolesResponse } from "@/lib/api/roles";

export const KIND_LABELS: Record<YearEndKind, string> = {
  graduating: "卒業の対象",
  continuing: "進級",
  review: "要確認",
};

const ACTION_LABELS: Record<YearEndAction, string> = {
  obog: "OB/OG に変更",
  grade_up: "進級",
  keep: "変更しない",
  manual: "管理者が確認",
  applied: "反映済み",
};

/** 一括反映で行うこと。進級では変わる学年も示す */
export function actionLabel(member: YearEndMember): string {
  if (!member.action) return "—";
  if (member.action === "grade_up" && member.grade !== null) return `${member.grade} 年 → ${member.grade + 1} 年`;
  return ACTION_LABELS[member.action];
}

export function countActions(members: YearEndMember[]): Record<YearEndAction, number> {
  const counts = { obog: 0, grade_up: 0, keep: 0, manual: 0, applied: 0 };
  for (const { action } of members) if (action) counts[action] += 1;
  return counts;
}

const APPLY_ERRORS: Record<string, string> = {
  plan_changed: "確認した後に、反映する内容が変わりました。何も変更していません。最新の一覧を確認して、もう一度反映してください。",
  still_open: "締め切りの前は反映できません。",
  obog_role_not_configured: "OB/OG のロールが設定されていないため、反映できません。システムの担当者に連絡してください。",
};

/** who は、原因の人の表示名（分かるときだけ） */
export function applyErrorMessage(code: string | null, who?: string): string {
  if (code === "membership_assignment_invalid") {
    return `${who ? `${who} さん` : "一部の人"}に、ほかの会員種別（sub垢 など）のロールも付いているため、反映できませんでした。だれの内容も変更していません。ロール管理のページで余分なロールを外してから、もう一度反映してください。`;
  }
  return (code && APPLY_ERRORS[code]) || "反映できませんでした。何も変更していません。時間をおいて再度お試しください。";
}

/** Discord への送信（push）が成功と分からなかったときの文言（#180） */
export function yearEndPushErrorMessage(pending: PushRolesResponse["pending"]): string {
  switch (pending) {
    case "in_progress":
      return "別の反映を実行しているため、Discord へ送信しませんでした。数分待ってから「Discord に反映し直す」を押してください。";
    case "unknown":
      return "Discord のロールの変更が終わったか確認できませんでした。変更が続いている可能性があるため、数分待ってから「Discord に反映し直す」を押してください。";
    default:
      return "Discord のロールの変更に失敗しました。時間をおいて「Discord に反映し直す」を押してください。";
  }
}

export type YearEndFilters = {
  kind: "all" | YearEndKind;
  /** none は未回答 */
  /** needs_number は、進学して新しい学生番号が未登録の人 */
  answer: "all" | "none" | "needs_number" | YearEndAnswer;
};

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
    (member) =>
      (kind === "all" || member.kind === kind) &&
      (answer === "all" || (answer === "needs_number" ? member.needs_new_student_number : (member.answer ?? "none") === answer)),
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
