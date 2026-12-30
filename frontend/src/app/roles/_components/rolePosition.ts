import type { Category, Role } from "@/types/roles";

export function calcNewRoleInsertionIndex(
  roles: Role[],
  categories: Category[],
  categoryId: string | null
): number {
  const orderedRoles = [...roles].sort((a, b) => b.position - a.position);
  const orderedCategories = [...categories].sort((a, b) => a.display_order - b.display_order);
  let insertionIndex = orderedRoles.length;
  const categoryIndex = orderedCategories.findIndex((category) => category.id === categoryId);

  if (categoryIndex !== -1) {
    const selectedCategory = orderedCategories[categoryIndex];
    const rolesInCategory = (id: string) => orderedRoles.filter((role) => role.category_id === id);
    const selectedRoles = rolesInCategory(selectedCategory.id);

    if (selectedRoles.length > 0) {
      const bottomRole = selectedRoles[selectedRoles.length - 1];
      insertionIndex = orderedRoles.findIndex((role) => role.role_id === bottomRole.role_id) + 1;
    } else {
      const previousCategory = orderedCategories
        .slice(0, categoryIndex)
        .reverse()
        .find((category) => rolesInCategory(category.id).length > 0);

      if (previousCategory) {
        const previousRoles = rolesInCategory(previousCategory.id);
        const bottomRole = previousRoles[previousRoles.length - 1];
        insertionIndex = orderedRoles.findIndex((role) => role.role_id === bottomRole.role_id) + 1;
      } else {
        const nextCategory = orderedCategories
          .slice(categoryIndex + 1)
          .find((category) => rolesInCategory(category.id).length > 0);

        if (nextCategory) {
          const topRole = rolesInCategory(nextCategory.id)[0];
          insertionIndex = orderedRoles.findIndex((role) => role.role_id === topRole.role_id);
        }
      }
    }
  }

  // Discord で Bot の最上位ロール以上の位置にあるロールの中で一番下より、上には入れない（Backend の _new_role_index と同じ規則）
  const minimumIndex = orderedRoles.findLastIndex((role) => role.is_locked) + 1;

  return Math.max(minimumIndex, Math.min(insertionIndex, orderedRoles.length));
}

/**
 * 並び替えた後の全ロール（position は上から振り直す）を返す。順序が変わらなければ null を返す。
 * roles は上からの順、orderedIds は画面に出ているロールの新しい順（検索中やカテゴリ内では一部だけ）。
 *
 * Bot の最上位ロール以上のロール（is_locked）は、順序を保ったまま一番上にまとめる。Discord では必ず上にあり、
 * ほかのロールをその上へ動かそうとすると、並び替え全体を Discord に拒否されるため。
 * Discord で直接動かしたロールや削除されたロールが残り、DB の並びが Discord とずれているときに、違いが出る
 */
export function reorderRoles<T extends Pick<Role, "role_id" | "position" | "is_locked">>(
  roles: readonly T[],
  orderedIds: readonly string[],
): T[] | null {
  const targetIds = new Set(orderedIds);
  const roleMap = new Map(roles.map((r) => [r.role_id, r]));
  const group = orderedIds.map((id) => roleMap.get(id)).filter((r): r is T => r !== undefined);
  if (group.length !== orderedIds.length) return null;
  let pointer = 0;
  const moved = roles.map((r) => (targetIds.has(r.role_id) ? group[pointer++] : r));
  const result = [...roles.filter((r) => r.is_locked), ...moved.filter((r) => !r.is_locked)];
  if (result.every((r, i) => r === roles[i])) return null;
  return result.map((r, i) => ({ ...r, position: result.length - i }));
}
