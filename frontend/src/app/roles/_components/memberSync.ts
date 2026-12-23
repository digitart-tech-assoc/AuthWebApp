// 役割: メンバー同期と、同期後にロール一覧側のメンバー情報を更新するかの判断

import type { SyncMembersResult } from "@/actions/members";

/**
 * 同期を実行し、成功したらロール一覧側へ知らせる。
 * 同期で操作者が admin でなくなったときは、メンバー情報の取得が 403 になるため知らせない（#210）
 */
export async function syncAndNotify(
	sync: () => Promise<SyncMembersResult>,
	onSynced: () => void,
): Promise<SyncMembersResult> {
	const result = await sync();
	if (result.ok && result.data.operator_is_admin !== false) onSynced();
	return result;
}
