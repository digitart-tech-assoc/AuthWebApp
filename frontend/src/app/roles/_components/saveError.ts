// 役割: マニフェストの保存エラーと、Discord への反映（push）のエラーを、利用者向けの文言にする

import type { PushRolesResponse } from "@/lib/api/roles";
import type { Member, Role } from "@/types/roles";

/** 保存エラーの detail から取り出した、原因の情報（#263）。形式が合わない項目は undefined にする */
export type SaveErrorCause = {
  code?: string;
  /** membership_assignment_invalid / assignment_change_conflict: 原因のメンバーの Discord ID */
  discordId?: string;
  /** membership_assignment_invalid: 原因の会員種別 */
  membershipTypes?: string[];
  /** membership_assignment_invalid: partial（一部だけ付け外し）/ exclusive（同時に持てない組）/ FIXED_REASONS のキー */
  reason?: string;
  /** protected_role_assignment / assignment_change_conflict: 原因のロール ID */
  roleId?: string;
};

// 画面に出す種別名。Backend の値をそのまま表示しないよう、ここにある種別だけを扱う
const MEMBERSHIP_TYPE_LABELS: Record<string, string> = {
  member: "member",
  sub_user: "sub垢",
  pre_member: "pre-member",
  obog: "OB/OG",
};

// 種別のロールを付けられなかった理由（sub垢 は #364、統合した前のアカウントは #429）
const FIXED_REASONS: ReadonlyMap<string, string> = new Map([
  ["owner_required", "sub垢 を付けるには、持ち主を選んでください。"],
  ["owner_not_eligible", "選んだ持ち主が member でも OB/OG でもないため、sub垢 を付けられません。"],
  ["owner_limit_reached", "選んだ持ち主には、すでにサブアカウントがあります（1 人 1 つまで）。"],
  ["has_member_records", "支払いの記録か学生情報があるため、sub垢 を付けられません。"],
  ["former_account", "別のアカウントに統合した前のアカウントのため、会員種別のロールを付けられません。"],
]);

const SNOWFLAKE_PATTERN = /^\d+$/;

function asString(value: unknown): string | undefined {
  return typeof value === "string" ? value : undefined;
}

/** エラーレスポンスの detail から原因の情報を取り出す（取り出せなければ空のオブジェクト） */
export async function readSaveErrorCause(res: Response): Promise<SaveErrorCause> {
  try {
    const body: unknown = await res.json();
    const detail = (body as { detail?: unknown } | null)?.detail;
    if (typeof detail !== "object" || detail === null) return {};
    const d = detail as Record<string, unknown>;
    const types = d.membership_types;
    return {
      code: asString(d.code),
      discordId: asString(d.discord_id),
      membershipTypes:
        Array.isArray(types) && types.every((t) => typeof t === "string") ? (types as string[]) : undefined,
      reason: asString(d.reason),
      roleId: asString(d.role_id),
    };
  } catch {
    return {};
  }
}

/** 原因のメンバーの表示名。読み込み済みの一覧になければ ID を返す。ID の形式でなければ undefined */
function memberLabel(discordId: string | undefined, members: Member[]): string | undefined {
  if (!discordId) return undefined;
  const member = members.find((m) => m.user_id === discordId);
  if (member) return `${member.display_name || member.username} さん`;
  return SNOWFLAKE_PATTERN.test(discordId) ? `Discord ID ${discordId} のメンバー` : undefined;
}

/** 原因のロールの表示名。画面の一覧になければ ID を返す。ID の形式でなければ undefined */
function roleLabel(roleId: string | undefined, roles: Role[]): string | undefined {
  if (!roleId) return undefined;
  const role = roles.find((r) => r.role_id === roleId);
  if (role) return `ロール「${role.name}」`;
  return SNOWFLAKE_PATTERN.test(roleId) ? `ロール（ID ${roleId}）` : undefined;
}

/** 原因のメンバーと種別を示す文言。必要な情報がそろわなければ undefined */
function membershipCauseMessage(cause: SaveErrorCause, members: Member[]): string | undefined {
  const who = memberLabel(cause.discordId, members);
  const fixedReason = FIXED_REASONS.get(cause.reason ?? "");
  if (who && fixedReason) return `${who}: ${fixedReason}`;
  const types = cause.membershipTypes?.map((t) => MEMBERSHIP_TYPE_LABELS[t]);
  if (!who || !types || types.length === 0 || types.some((t) => t === undefined)) return undefined;
  if (cause.reason === "exclusive" && types.length === 2) {
    return `${who}: 会員種別 ${types[0]} と ${types[1]} のロールは同時に付けられません。`;
  }
  if (cause.reason === "partial" && types.length === 1) {
    return `${who}: 会員種別 ${types[0]} のロールは、すべて付けるか、すべて外してください。`;
  }
  return undefined;
}

/**
 * マニフェストの保存に失敗したときの文言。
 * Backend の文言（detail.message）は使わず、detail.code で出し分ける（#251、docs/logging-and-errors.md §3.3）。
 * 原因の ID が分かる場合は、画面に読み込み済みの一覧から名前を引いて示す（#263）。
 */
export function saveErrorMessage(cause: SaveErrorCause, roles: Role[], members: Member[]): string {
  switch (cause.code) {
    case "membership_assignment_invalid": {
      const detail = membershipCauseMessage(cause, members);
      if (detail) return `保存できませんでした。${detail}`;
      return "会員種別のロールの組み合わせが正しくないため、保存できませんでした。member・sub垢・OB/OG・pre-member は、1 人に 1 つしか付けられません。種別のロールが複数ある場合は、すべて付けるか、すべて外してください。";
    }
    case "protected_role_assignment": {
      const role = roleLabel(cause.roleId, roles);
      if (role) {
        return `保存できませんでした。${role}は Bot が操作できないため、割当を変更できません。Discord で直接変更してください。`;
      }
      return "Bot が操作できないロール（admin など）の割当が含まれているため、保存できませんでした。これらのロールは Discord で直接変更してください。";
    }
    case "assignment_change_conflict": {
      // 画面は差分から added / removed を作るため通常は起きない（#228）
      const role = roleLabel(cause.roleId, roles);
      const who = memberLabel(cause.discordId, members);
      if (role && who) {
        return `保存できませんでした。${role}で、${who}の追加と削除が同時に指定されています。画面を再読み込みしてから、もう一度変更してください。`;
      }
      return "同じメンバーの追加と削除が同時に指定されているため、保存できませんでした。画面を再読み込みしてから、もう一度変更してください。";
    }
    case "role_limit_exceeded":
      // 保存後のロール数が Discord の上限を超える（#235）
      return "ロール数が Discord の上限を超えるため、保存できませんでした。不要なロールを削除してから保存してください。";
    case "discord_unavailable":
      return "Discord からロールの情報を取得できなかったため、保存できませんでした。時間をおいて再度お試しください。";
    default:
      return "保存に失敗しました。再度お試しください。";
  }
}

/** Discord にロールがない会員種別の表示。画面で扱わない種別が含まれるときは、種別名を出さない */
function missingTypesText(types: string[]): string {
  const labels = types.map((t) => (t === "admin" ? "admin" : MEMBERSHIP_TYPE_LABELS[t]));
  return labels.some((label) => label === undefined) ? "" : `（${labels.join("、")}）`;
}

/**
 * DB への保存後、Discord への反映（push）に失敗したときの文言。
 * Backend の errors の文言は表示せず、件数だけを示す（失敗の内容は Backend のログで確認する）。
 */
export function pushErrorMessage(result: PushRolesResponse): string {
  // push は DB と Discord の差分を送るため、反映されなかった変更は次の保存でまとめて反映される。
  // 新しいロールは push で ID が変わるため、続けて操作する前に再読み込みを案内する（#180）
  const nextSave = "反映されていない変更は、次にロールを変更して保存したときに、まとめて反映されます。";
  if (result.pending === "in_progress") {
    return `DB保存は完了しましたが、別の反映を実行しているため、Discordへ送信しませんでした。数分待ってから、ページを再読み込みしてください。${nextSave}`;
  }
  if (result.pending === "unknown") {
    return `DB保存は完了しましたが、Discordへの反映の結果を確認できませんでした。反映が続いている可能性があるため、すぐに保存し直さず、数分待ってからページを再読み込みし、Discordのロールを確認してください。${nextSave}`;
  }
  const failedCount = result.errors?.length ?? 0;
  const failed = `DB保存は完了しましたが、Discordへの反映に失敗しました${failedCount > 0 ? `（${failedCount} 件）` : ""}。`;
  const missingTypes = result.missing_membership_types ?? [];

  if (missingTypes.length > 0) {
    // 保存し直しても直らず、Discord で作り直したロールが push で削除されるおそれがある（#377）。
    // 環境変数だけを更新しても、DB にない新しい ID のロールは push で削除されるため、両方の更新が必要なことを示す
    const missing = `会員種別${missingTypesText(missingTypes)}のロールが Discord に見つかりません。環境変数と DB の両方のロール ID を更新する必要があるため、更新が終わるまで保存せず、システム管理者に連絡してください。`;
    // 上限のままではロールを作り直せず ID も更新できないため、先に Discord で直接削除して枠を空ける。
    // 直接削除しただけのロールは DB に残り、push で作り直されるため、保存の前に管理画面でも削除する
    // どちらの場合も、画面が古いロール ID を持ったまま保存すると DB に古い ID が復活するため、再読み込みを案内する
    const recovery = result.role_limit_reached
      ? "また、Discord のロール数が上限に達しているため、このままでは会員種別のロールを作り直せません。システム管理者が Discord で直接、不要なロールを削除して枠を空け、会員種別のロールを作り直してから、環境変数と DB の両方のロール ID を更新してください。更新が終わったら、ページを再読み込みしてから、Discord で削除したロールを管理画面でも削除して保存してください。"
      : "更新が終わったら、ページを再読み込みしてから操作してください。";
    return `${failed}${missing}${recovery}`;
  }
  if (result.role_limit_reached) {
    // Discord のロール数の上限でロールを作成できなかった（#235）。ほかの失敗も件数に含めて示す
    return `${failed}Discord のロール数が上限に達しているため、一部のロールを作成できませんでした。不要なロールを削除して保存すると、Discord への反映もやり直されます。`;
  }
  return `${failed}時間をおいて再度お試しください。`;
}
