// 役割: ロールの並び順（#327）
// position はカテゴリ内の順序（大きいほど上）で、全体の順序はカテゴリの順番から導く。
// Backend にも同じ規則の関数がある（backend/app/core/role_order.py）。変えるときは両方を変える

import type { Category, Role } from "@/types/roles";

type SortableRole = Pick<Role, "role_id" | "name" | "position" | "category_id" | "is_locked">;
type SortableCategory = Pick<Category, "id" | "name" | "display_order">;

// Backend と同じく、文字コード順で比べる
const compareText = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

/**
 * ロールを上から並べる。Bot の最上位ロール以上のロール（is_locked）→ カテゴリ順 → 未分類の順で、
 * それぞれの中は position の降順
 */
export function sortRoles<T extends SortableRole>(roles: readonly T[], categories: readonly SortableCategory[]): T[] {
  const rank = new Map(
    [...categories]
      .sort((a, b) => a.display_order - b.display_order || compareText(a.name, b.name) || compareText(a.id, b.id))
      .map((category, index) => [category.id, index]),
  );
  const group = (role: T) => (role.is_locked ? -1 : (rank.get(role.category_id ?? "") ?? rank.size));
  return [...roles].sort(
    (a, b) =>
      group(a) - group(b) || b.position - a.position || compareText(a.name, b.name) || compareText(a.role_id, b.role_id),
  );
}

/** カテゴリ（null は未分類）の末尾に入れるロールの position。ほかのロールの position は変えなくてよい */
export function positionAtBottom(roles: readonly SortableRole[], categoryId: string | null): number {
  const positions = roles.filter((r) => !r.is_locked && r.category_id === categoryId).map((r) => r.position);
  return positions.length > 0 ? Math.min(...positions) - 1 : 1;
}

/** 新しいカテゴリを一番下に置く display_order。削除で番号が欠けていても、既存のカテゴリと重ならない */
export function nextDisplayOrder(categories: readonly Pick<Category, "display_order">[]): number {
  return Math.max(-1, ...categories.map((c) => c.display_order)) + 1;
}

/** roleIds のロールを、順序を保ったままカテゴリ（null は未分類）の末尾へ移す。すでにそのカテゴリにあるロールは変えない */
export function moveToCategory<T extends SortableRole>(
  roles: readonly T[],
  categories: readonly SortableCategory[],
  roleIds: ReadonlySet<string>,
  categoryId: string | null,
): T[] {
  let next = [...roles];
  for (const { role_id } of sortRoles(roles, categories)) {
    const role = next.find((r) => r.role_id === role_id)!;
    if (!roleIds.has(role_id) || role.category_id === categoryId) continue;
    // Bot 以上のロールは、カテゴリが変わっても Discord での順序のまま動かない
    const position = role.is_locked ? role.position : positionAtBottom(next, categoryId);
    next = next.map((r) => (r.role_id === role_id ? { ...r, category_id: categoryId, position } : r));
  }
  return next;
}

/**
 * 同じカテゴリのロールを並び替える。orderedIds は画面に出ているロールの新しい順（検索中は一部だけ）。
 * 出ていないロールの場所は変えず、position が変わったロールだけを作り直す。
 * 順序が変わらないとき（Bot 以上のロールの上へのドロップなど）は null を返す
 */
export function reorderInCategory<T extends SortableRole>(
  roles: readonly T[],
  categories: readonly SortableCategory[],
  orderedIds: readonly string[],
): T[] | null {
  const byId = new Map(roles.map((r) => [r.role_id, r]));
  const moving = orderedIds.map((id) => byId.get(id)).filter((r): r is T => r !== undefined && !r.is_locked);
  if (moving.length === 0) return null;
  const categoryId = moving[0].category_id;
  if (moving.some((r) => r.category_id !== categoryId)) return null;

  const current = sortRoles(roles, categories).filter((r) => !r.is_locked && r.category_id === categoryId);
  const movingIds = new Set(moving.map((r) => r.role_id));
  let pointer = 0;
  const reordered = current.map((r) => (movingIds.has(r.role_id) ? moving[pointer++] : r));
  if (reordered.every((r, i) => r === current[i])) return null;
  // 今の値を上から割り当て直す。重複していれば、下から順に 1 ずつ大きくして分ける
  const positions = current.map((r) => r.position);
  for (let i = positions.length - 2; i >= 0; i--) positions[i] = Math.max(positions[i], positions[i + 1] + 1);
  const nextPosition = new Map(reordered.map((r, i) => [r.role_id, positions[i]]));
  return roles.map((r) => {
    const position = nextPosition.get(r.role_id) ?? r.position;
    return position === r.position ? r : { ...r, position };
  });
}
