// 役割: sub垢 を付ける人の持ち主（本アカウント）の、選択肢と送信内容を決める（#364）

import type { Member, Role, RoleAssignmentChange } from "@/types/roles";

/** サブアカウントの Discord ID -> 持ち主の Discord ID */
export type SubAccountOwners = Record<string, string>;

/**
 * 持ち主に選べるメンバー。手元の割当で member か OB/OG のロールを持ち、sub垢 を持たない人。
 * すでにサブアカウントがある人かどうかは画面では分からないため、保存のときに Backend が確認する
 */
export function ownerCandidates(
  roles: readonly Role[],
  membersByRole: Record<string, string[]>,
  members: readonly Member[],
): Member[] {
  const holders = (types: readonly string[]) =>
    new Set(
      roles
        .filter((r) => types.includes(r.membership_type ?? ""))
        .flatMap((r) => membersByRole[r.role_id] ?? []),
    );
  const eligible = holders(["member", "obog"]);
  const subAccounts = holders(["sub_user"]);
  return members.filter((m) => eligible.has(m.user_id) && !subAccounts.has(m.user_id));
}

/** 保存で sub垢 を新しく付ける人の分だけを取り出す。選んだ後に付与を取り消した人の分は送らない */
export function pickSubAccountOwners(
  roles: readonly Role[],
  changes: Record<string, RoleAssignmentChange>,
  owners: SubAccountOwners,
): SubAccountOwners {
  const addedIds = roles
    .filter((r) => r.membership_type === "sub_user")
    .flatMap((r) => changes[r.role_id]?.added ?? []);
  return Object.fromEntries(addedIds.filter((id) => owners[id]).map((id) => [id, owners[id]]));
}
