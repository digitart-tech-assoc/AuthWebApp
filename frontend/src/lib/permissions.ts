// 役割: アプリロール（app_role）に基づく権限判定

/** アプリ上で member と同等の権限を持つロール（obog / sub_user は member と同じ操作が可能） */
const MEMBER_PRIVILEGED_ROLES: ReadonlySet<string> = new Set(["member", "sub_user", "obog"]);

const ROLE_LABELS: ReadonlyMap<string, string> = new Map([
	["admin", "管理者"],
	["member", "メンバー"],
	["sub_user", "サブアカウント"],
	["obog", "OB/OG"],
	["pre_member", "入会予定メンバー"],
]);

/** 画面に出す権限の表示名。権限がない（none）、または取得できないときは null */
export function roleLabel(role: string | null | undefined): string | null {
	return ROLE_LABELS.get(role ?? "") ?? null;
}

/** 特権ユーザー（admin）か */
export function isAdmin(role: string | null | undefined): boolean {
	return role === "admin";
}

/** 会員向け機能を利用できるか（member / sub_user / obog のいずれか、または admin） */
export function hasMemberPrivilege(role: string | null | undefined): boolean {
	return isAdmin(role) || MEMBER_PRIVILEGED_ROLES.has(role ?? "");
}

/** 学生プロフィールを登録・編集できるか。サブアカウントは、本アカウントと学生情報が重複するため登録できない */
export function canEditStudentProfile(role: string | null | undefined): boolean {
	return hasMemberPrivilege(role) && role !== "sub_user";
}
