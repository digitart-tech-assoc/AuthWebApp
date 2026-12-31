// ロール・権限・マニフェスト関連の共通型定義

export type Category = {
  id: string;
  name: string;
  display_order: number;
  is_collapsed: boolean;
  permissions: number;
  is_restricted: boolean;
};

export type Role = {
  role_id: string;
  name: string;
  hoist: boolean;
  mentionable: boolean;
  permissions: number;
  /** カテゴリ内の順序（大きいほど上）。全体の並び順は sortRoles（roleOrder.ts）で導く（#327） */
  position: number;
  color: string;
  category_id: string | null;
  is_our_bot?: boolean;
  /** 会員種別のロールなら種別名（GET /api/v1/manifest でだけ返る。保存では使わない） */
  membership_type?: string | null;
  /** Bot が操作できるロールか（GET /api/v1/manifest でだけ返る。保存では使わない。#213） */
  bot_manageable: boolean;
  /** Bot が並び替えられるロールか。Bot より下の連携サービス用のロールは、編集できなくても true（GET でだけ返る） */
  bot_movable: boolean;
  /** Bot の最上位ロール以上のロールか。並び順の最上部に固定する（GET /api/v1/manifest でだけ返る。保存では使わない。#327） */
  is_locked: boolean;
};

/** 割当を保存すると会員権限（user_memberships）も変わる種別（#251）。admin は Discord で直接付け外しする */
export const SAVE_MANAGED_MEMBERSHIP_TYPES = ["member", "sub_user", "obog", "pre_member"] as const;

export type ManifestCategory = Category;
export type ManifestRole = Omit<Role, "is_our_bot">;

export type Manifest = {
  categories: ManifestCategory[];
  roles: ManifestRole[];
  /** Bot の実効権限。Bot の操作可能範囲を特定できなければ null（このとき、全ロールの bot_manageable と bot_movable が false になる） */
  bot_permissions: number | null;
};

export type Member = {
  user_id: string;
  username: string;
  display_name: string | null;
  avatar: string | null;
};

export type PermissionTarget = {
  /** "category" | "role" */
  kind: "category" | "role";
  id: string;
  name: string;
  /** For roles: the parent category permissions (for inheritance display) */
  categoryPermissions?: number;
  currentPermissions: number;
  roleDotColor?: string;
};

export type RoleDiffData = {
  roleAdded: { role: Role; memberCount: number }[];
  memberAssigned: { roleId: string; roleName: string; added: string[]; removed: string[]; changesMembership: boolean }[];
  permissionEdited: { roleId: string; roleName: string; oldPermissions: string; newPermissions: string }[];
  orderChanged: { roleId: string; roleName: string; oldRank: number; newRank: number }[];
  roleDeleted: Role[];
  categoriesAdded: Category[];
  categoriesDeleted: Category[];
};

/** 1 ロール分の割当の差分（#228）。送ったメンバーだけが追加・削除され、それ以外のメンバーの割当は変わらない */
export interface RoleAssignmentChange {
  added: string[];
  removed: string[];
}

export interface ManifestPatchPayload {
  upsert_categories: Category[];
  delete_category_ids: string[];
  upsert_roles: Role[];
  delete_role_ids: string[];
  /** role_id -> 割当の差分。追加・削除のどちらもないロールは含めない */
  role_assignment_changes: Record<string, RoleAssignmentChange>;
  /** sub垢 を新しく付ける人の Discord ID -> 持ち主の Discord ID（#364） */
  sub_account_owners: Record<string, string>;
}



/** push で Discord に反映するロールの値 */
export type RoleDriftFields = Pick<Role, "name" | "color" | "hoist" | "mentionable" | "permissions">;

/** 最後の push の後に Discord で直接行われた変更（GET /api/v1/roles/push/preview。#323） */
export type RoleDrift = {
  /** discord には、変わったフィールドの Discord の値だけが入る */
  changed: { role_id: string; name: string; discord: Partial<RoleDriftFields> }[];
  added: { role_id: string; name: string }[];
  /** recreated が false のロール（会員種別）は、push で作り直されない */
  removed: { role_id: string; name: string; recreated: boolean }[];
};
