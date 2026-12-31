import { SAVE_MANAGED_MEMBERSHIP_TYPES } from "@/types/roles";
import type { Role, Category, RoleDiffData, ManifestPatchPayload, RoleAssignmentChange } from "@/types/roles";
import { sortRoles } from "./roleOrder";
import { pickSubAccountOwners, type SubAccountOwners } from "./subAccountOwners";
export type { ManifestPatchPayload };

/**
 * 1 ロール分の割当の差分を求める（画面を開いた時点の一覧 base と、手元で変更した一覧 next の差）。
 * 重複した ID は 1 件にまとめる
 */
export function diffAssignments(base: readonly string[], next: readonly string[]): RoleAssignmentChange {
  const baseSet = new Set(base);
  const nextSet = new Set(next);
  return {
    added: [...nextSet].filter((m) => !baseSet.has(m)),
    removed: [...baseSet].filter((m) => !nextSet.has(m)),
  };
}

/**
 * 初期状態（ベース）と現在の変更状態を比較し、モーダル表示用の差分オブジェクトを生成する
 */
export function calculateDifferences(
  nextRoles: Role[],
  baseRoles: Role[],
  nextCats: Category[],
  baseCategories: Category[],
  membersByRole: Record<string, string[]>,
  baseMembersByRole: Record<string, string[]>
): RoleDiffData {
  const nextRoleIds = new Set(nextRoles.map((r) => r.role_id));
  const baseRoleIds = new Set(baseRoles.map((r) => r.role_id));

  const addedRoles = nextRoles.filter((r) => !baseRoleIds.has(r.role_id));
  const deletedRoles = baseRoles.filter((r) => !nextRoleIds.has(r.role_id));

  // ロールの権限変更・順序変更の検知
  const permissionEdited: { roleId: string; roleName: string; oldPermissions: string; newPermissions: string }[] = [];
  const orderChanged: { roleId: string; roleName: string; oldRank: number; newRank: number }[] = [];
  // 追加・削除したロールを除き、カテゴリ順から導いた全体の順位で比べる（カテゴリの移動でも変わる。#327）
  const baseOrder = sortRoles(baseRoles, baseCategories)
    .filter((role) => nextRoleIds.has(role.role_id))
    .map((role) => role.role_id);
  const nextOrder = sortRoles(nextRoles, nextCats)
    .filter((role) => baseRoleIds.has(role.role_id))
    .map((role) => role.role_id);
  const baseRank = new Map(baseOrder.map((roleId, index) => [roleId, index]));
  const nextRank = new Map(nextOrder.map((roleId, index) => [roleId, index]));

  for (const nextRole of nextRoles) {
    if (!baseRoleIds.has(nextRole.role_id)) continue;
    const baseRole = baseRoles.find((r) => r.role_id === nextRole.role_id)!;

    if (baseRole.permissions !== nextRole.permissions) {
      permissionEdited.push({
        roleId: nextRole.role_id,
        roleName: nextRole.name,
        oldPermissions: String(baseRole.permissions || "0"),
        newPermissions: String(nextRole.permissions || "0"),
      });
    }

    const oldRank = baseRank.get(nextRole.role_id)!;
    const newRank = nextRank.get(nextRole.role_id)!;
    if (oldRank !== newRank) {
      orderChanged.push({
        roleId: nextRole.role_id,
        roleName: nextRole.name,
        oldRank: oldRank + 1,
        newRank: newRank + 1,
      });
    }
  }

  orderChanged.sort((a, b) => a.newRank - b.newRank);

  // メンバー割り当て変更の検知
  const roleAdded: { role: Role; memberCount: number }[] = addedRoles.map((r) => ({
    role: r,
    memberCount: (membersByRole[r.role_id] || []).length,
  }));

  const memberAssigned: RoleDiffData["memberAssigned"] = [];
  const baseRoleMap = new Map(baseRoles.map((r) => [r.role_id, r]));
  const managedTypes: readonly string[] = SAVE_MANAGED_MEMBERSHIP_TYPES;

  for (const roleId of baseRoleIds) {
    const { added: addedMembers, removed: removedMembers } = diffAssignments(
      baseMembersByRole[roleId] || [],
      membersByRole[roleId] || []
    );

    if (addedMembers.length > 0 || removedMembers.length > 0) {
      const baseRole = baseRoleMap.get(roleId);
      memberAssigned.push({
        roleId,
        roleName: baseRole?.name || roleId,
        added: addedMembers,
        removed: removedMembers,
        changesMembership: managedTypes.includes(baseRole?.membership_type ?? ""),
      });
    }
  }

  // カテゴリ変更の検知
  const nextCatIds = new Set(nextCats.map((c) => c.id));
  const baseCatIds = new Set(baseCategories.map((c) => c.id));

  const categoriesAdded = nextCats.filter((c) => !baseCatIds.has(c.id));
  const categoriesDeleted = baseCategories.filter((c) => !nextCatIds.has(c.id));

  return {
    roleAdded,
    memberAssigned,
    permissionEdited,
    orderChanged,
    roleDeleted: deletedRoles,
    categoriesAdded,
    categoriesDeleted,
  };
}

/**
 * バックエンド（PATCH /api/manifest）に送信する差分ペイロードを構築する
 */
export function buildManifestPatchPayload(
  pendingRoles: Role[],
  baseRoles: Role[],
  pendingCats: Category[],
  baseCategories: Category[],
  membersByRole: Record<string, string[]>,
  initialAssignments: Record<string, string[]>,
  subAccountOwners: SubAccountOwners
): { payload: ManifestPatchPayload; hasDiff: boolean } {
  const upsertCategories = pendingCats.filter((c) => {
    const init = baseCategories.find((i) => i.id === c.id);
    return !init || JSON.stringify(init) !== JSON.stringify(c);
  });
  const deleteCatIds = baseCategories.filter((c) => !pendingCats.find((n) => n.id === c.id)).map((c) => c.id);

  const upsertRoles = pendingRoles.filter((r) => {
    const init = baseRoles.find((i) => i.role_id === r.role_id);
    return !init || JSON.stringify(init) !== JSON.stringify(r);
  });
  const deleteRoleIds = baseRoles.filter((r) => !pendingRoles.find((n) => n.role_id === r.role_id)).map((r) => r.role_id);

  // 追加・削除したメンバーだけを送る（#228）。全員分を送ると、画面を開いた後に
  // ほかの操作（self-batch・ほかの管理者の保存など）で付いた割当を外してしまうため
  const roleAssignmentChanges: Record<string, RoleAssignmentChange> = {};
  // 手元の一覧からロールのキーが消えた場合も、画面を開いた時点のメンバーを removed として送れるよう、両方のキーを見る
  const assignmentRoleIds = new Set([...Object.keys(initialAssignments), ...Object.keys(membersByRole)]);
  for (const roleId of assignmentRoleIds) {
    const change = diffAssignments(initialAssignments[roleId] || [], membersByRole[roleId] || []);
    if (change.added.length > 0 || change.removed.length > 0) {
      // 送る内容が毎回同じ順になるよう ID 順に並べる（確認モーダルの表示順は変えないため、ここでだけ並べる）
      roleAssignmentChanges[roleId] = { added: [...change.added].sort(), removed: [...change.removed].sort() };
    }
  }

  const payload: ManifestPatchPayload = {
    upsert_categories: upsertCategories,
    delete_category_ids: deleteCatIds,
    upsert_roles: upsertRoles,
    delete_role_ids: deleteRoleIds,
    role_assignment_changes: roleAssignmentChanges,
    sub_account_owners: pickSubAccountOwners(pendingRoles, roleAssignmentChanges, subAccountOwners),
  };

  const hasDiff =
    upsertCategories.length > 0 ||
    deleteCatIds.length > 0 ||
    upsertRoles.length > 0 ||
    deleteRoleIds.length > 0 ||
    Object.keys(roleAssignmentChanges).length > 0;

  return { payload, hasDiff };
}
