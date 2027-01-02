// 役割: アカウントの統合の画面の表示と文言（Backend の文言は使わず、code から決める）

import type { FoundAccount, MergeAccount, MergePreview } from "@/actions/personMerge";

const MEMBERSHIP_LABELS: Record<string, string> = { member: "会員", obog: "OB/OG", pre_member: "仮入会", sub_user: "サブアカウント" };

export function membershipLabel(types: string[]): string {
  return types.map((type) => MEMBERSHIP_LABELS[type] ?? type).join("・") || "なし";
}

/** 人を見分けるための名前。氏名がなければ Discord 名 */
export function accountName(account: MergeAccount): string {
  return account.name || account.display_name || account.username || "名前を取得できないアカウント";
}

/** 「見本（sample_user）」のような Discord 名 */
export function discordLabel(account: MergeAccount): string {
  const { username, display_name } = account;
  if (!username) return display_name || "—";
  return display_name && display_name !== username ? `${display_name}（${username}）` : username;
}

/** 検索の結果に出す、サーバーにいるかどうか（最後の「Discord から同期」の時点） */
export function serverLabel(account: FoundAccount): string {
  if (account.account_type === "former") return "統合済みの前のアカウント";
  return account.in_server ? "サーバーに参加中" : "サーバーにいない";
}

/** 中止になる理由と、次にすること */
const BLOCKER_MESSAGES: Record<string, string> = {
  same_account: "前のアカウントと今のアカウントに、同じものを選んでいます。",
  old_not_found: "前のアカウントに、引き継ぐ記録がありません。選んだアカウントが正しいか確認してください。",
  old_in_server: "前のアカウントが、まだサーバーにいます。前のアカウントでサーバーを抜けてもらい（使えないときは、管理者がサーバーから外し）、もう一度確認してください。",
  new_not_in_server: "今のアカウントが、サーバーにいません。今のアカウントで参加してもらってから、もう一度確認してください。",
  sub_account: "サブアカウントは統合できません。",
  already_merged: "この 2 つのアカウントは、すでに統合されています。",
  new_is_former: "今のアカウントは、ほかの人の前のアカウントとして統合されています。選んだアカウントが正しいか確認してください。",
  both_have_profile: "両方のアカウントに、学生情報が登録されています。別の人ではないか確認してください。",
  membership_conflict: "片方が会員、もう片方が OB/OG です。ロール管理でどちらかにそろえてから、もう一度確認してください。",
  sub_account_limit: "合わせると、サブアカウントの数が上限を超えます。ロール管理で、どちらかのサブアカウントを外してください。",
  role_not_configured: "引き継ぐ会員種別のロールが設定されていません。システムの担当者に連絡してください。",
  survey_overlap: "両方のアカウントで、同じ年度のアンケートに答えています。システムの担当者に連絡してください。",
  year_end_overlap: "両方のアカウントに、同じ年度の進級・卒業の回答があります。システムの担当者に連絡してください。",
  plan_changed: "確認した後に、統合する内容が変わりました。何も変更していません。もう一度、内容を確認してください。",
};

export function blockerMessage(code: string): string {
  return BLOCKER_MESSAGES[code] ?? "この 2 つのアカウントは統合できません。システムの担当者に連絡してください。";
}

/** 確認できなかったとき・統合できなかったときの文言 */
export function mergeErrorMessage(action: "preview" | "merge", code: string | null): string {
  if (code && BLOCKER_MESSAGES[code]) return BLOCKER_MESSAGES[code];
  return action === "preview"
    ? "内容を確認できませんでした。時間をおいて再度お試しください。"
    : "統合できたか確認できませんでした。もう一度「内容を確認する」を押し、すでに統合されていないか確認してください。";
}

const RECORD_LABELS: [keyof MergePreview["records"], string][] = [
  ["profile", "学生情報"],
  ["payments", "入会費の支払い"],
  ["join_requests", "仮入会の申請"],
  ["survey_responses", "アンケート"],
  ["year_end_responses", "進級・卒業の回答"],
  ["sub_accounts", "サブアカウント"],
];

/** 引き継ぐ記録。「学生情報」「仮入会の申請 2 件」のように、1 件なら件数を省く */
export function recordLabels(records: MergePreview["records"]): string[] {
  return RECORD_LABELS.filter(([key]) => records[key] > 0).map(([key, label]) => (records[key] > 1 ? `${label} ${records[key]} 件` : label));
}

/** 両方にあって、値が違う項目か（別の人どうしの統合を防ぐため、目立たせる）。空白の違いは無視する */
export function differs(a: string | null, b: string | null): boolean {
  const normalize = (value: string | null) => (value ?? "").normalize("NFKC").replace(/\s/g, "").toLowerCase();
  return normalize(a) !== "" && normalize(b) !== "" && normalize(a) !== normalize(b);
}
