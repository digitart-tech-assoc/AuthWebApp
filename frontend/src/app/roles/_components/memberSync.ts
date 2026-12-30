// 役割: メンバー同期と、同期後にロール一覧側のメンバー情報・割当を更新する範囲の判断

import type { MemberListResponse, SyncMembersResult } from "@/actions/members";

/**
 * 同期を実行し、成功したらロール一覧側へ知らせる。
 * 同期で操作者が admin でなくなったときは、メンバー情報の取得が 403 になるため知らせない（#210）
 */
export async function syncAndNotify(
	sync: () => Promise<SyncMembersResult>,
	onSynced: (data: MemberListResponse) => void,
): Promise<SyncMembersResult> {
	const result = await sync();
	if (result.ok && result.data.operator_is_admin !== false) onSynced(result.data);
	return result;
}

/**
 * 同期で Discord に合わせたロール（syncedRoleIds）の割当だけを、取り直した割当（fetched）に置き換える（#239）。
 * ほかのロールの割当は、保存していない変更を消さないよう、そのまま残す
 */
export function replaceSyncedAssignments(
	current: Record<string, string[]>,
	fetched: Record<string, string[]>,
	syncedRoleIds: string[],
): Record<string, string[]> {
	const next = { ...current };
	for (const roleId of syncedRoleIds) next[roleId] = [...(fetched[roleId] ?? [])];
	return next;
}

/**
 * 保存の後に取り直した割当（fetched）を画面に反映する。OB/OG にした人の学年ロールなど、Backend が一緒に外した割当も反映される（#352）。
 * 保存した内容（saved）の後に画面で加えた変更は、消さずに取り直した割当へ載せる
 */
export function rebaseAssignments(
	current: Record<string, string[]>,
	saved: Record<string, string[]>,
	fetched: Record<string, string[]>,
): Record<string, string[]> {
	const next: Record<string, string[]> = {};
	for (const roleId of new Set([...Object.keys(fetched), ...Object.keys(current), ...Object.keys(saved)])) {
		const before = new Set(saved[roleId]);
		const after = new Set(current[roleId]);
		const kept = (fetched[roleId] ?? []).filter((id) => !before.has(id) || after.has(id));
		next[roleId] = [...new Set([...kept, ...[...after].filter((id) => !before.has(id))])];
	}
	return next;
}
