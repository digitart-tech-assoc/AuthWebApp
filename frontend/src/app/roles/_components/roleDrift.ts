// 役割: Discord で直接変更されたロールのうち、保存すると失われるものを表示用にまとめる（#323）

import type { Role, RoleDrift, RoleDriftFields } from "@/types/roles";

export type DriftItem = { roleId: string; name: string; details: string[] };
export type DriftSummary = { changed: DriftItem[]; added: DriftItem[]; removed: DriftItem[] };

const FIELD_LABELS: Record<keyof RoleDriftFields, string> = {
  name: "名前",
  color: "色",
  hoist: "メンバーを分けて表示",
  mentionable: "メンションを許可",
  permissions: "権限",
};

const formatValue = (value: string | number | boolean) =>
  typeof value === "boolean" ? (value ? "オン" : "オフ") : String(value);

const isSame = (a: string | number | boolean, b: string | number | boolean) =>
  String(a).toLowerCase() === String(b).toLowerCase();

/**
 * nextRoles（これから保存するロール）と比べ、画面で同じ値に編集済みの変更や、画面で削除したロールを除く。
 * 除いた変更は、保存しても失われない
 */
export function summarizeDrift(drift: RoleDrift, nextRoles: readonly Role[]): DriftSummary {
  const nextById = new Map(nextRoles.map((r) => [r.role_id, r]));
  const changed = drift.changed.flatMap(({ role_id, name, discord }) => {
    const next = nextById.get(role_id);
    // 画面で削除したロールは、削除の一覧に出ている
    if (!next) return [];
    const details = (Object.keys(FIELD_LABELS) as (keyof RoleDriftFields)[]).flatMap((field) => {
      const value = discord[field];
      if (value === undefined || (field === "name" ? value === next.name : isSame(value, next[field]))) return [];
      return [`${FIELD_LABELS[field]}: ${formatValue(value)} → ${formatValue(next[field])}`];
    });
    return details.length > 0 ? [{ roleId: role_id, name, details }] : [];
  });
  return {
    changed,
    added: drift.added.map((r) => ({ roleId: r.role_id, name: r.name, details: [] })),
    removed: drift.removed
      .filter((r) => nextById.has(r.role_id))
      .map((r) => ({
        roleId: r.role_id,
        name: r.name,
        details: r.recreated ? [] : ["会員種別のロールのため作り直されません。Discord で作り直し、ロール ID の設定を更新してください"],
      })),
  };
}
