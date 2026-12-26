// 役割: 進級・卒業の確認の回答の表示名（本人の画面と管理者の一覧で共通）

import type { YearEndAnswer, YearEndMember } from "@/actions/yearEnd";

export const ANSWER_LABELS: Record<YearEndAnswer, string> = {
  graduate: "卒業して抜ける",
  graduate_school: "本学の大学院に進学",
  stay: "留年・休学",
  leave: "退学・転出",
  other: "その他",
};

/** 届け出がないことが「進級」を意味する人の未回答は、未回答と呼ばない */
export function answerLabel(member: Pick<YearEndMember, "answer" | "after_leaving"> & { kind?: YearEndMember["kind"] }): string {
  if (member.answer === "leave") {
    return `${ANSWER_LABELS.leave}（${member.after_leaving === "obog" ? "OB/OG として残る" : "退会する"}）`;
  }
  if (member.answer) return ANSWER_LABELS[member.answer];
  return member.kind === "continuing" ? "届け出なし" : "未回答";
}

const SAVE_ERRORS: Record<string, string> = {
  closed: "届け出の受付は終了しています。変更がある場合は、お問い合わせから連絡してください。",
  not_member: "届け出を出せるのは会員だけです。",
};

export function saveErrorMessage(code: string | null): string {
  return (code && SAVE_ERRORS[code]) || "保存できませんでした。時間をおいて再度お試しください。";
}
