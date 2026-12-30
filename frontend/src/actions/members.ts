// 役割: メンバーリスト同期アクション

"use server";

import { getBackendAuthorizationHeader } from "@/lib/backendAuth";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/** user_memberships の 1 行（GET /api/v1/roles/lists） */
export interface MemberItem {
	discord_id: string;
	assigned_by: string | null;
	assigned_at: string | null;
}

/** POST /api/v1/roles/members/sync が返す同期後の user_memberships の 1 行 */
export interface SyncedMembershipRow extends MemberItem {
	membership_type: string;
	created_at: string | null;
}

/** sync で書き込まない会員種別（user_memberships を正とし、管理画面の割当の保存で変える。#251） */
export type DiffOnlyMembershipType = "member" | "sub_user" | "obog" | "pre_member";

/** 1 種別分の、Discord のロールと user_memberships の差分（Discord ID の一覧） */
export interface MembershipDiff {
	/** Discord でロールを持つが、会員種別の行がない */
	discord_only: string[];
	/** 会員種別の行があるが、Discord でロールを持たない */
	db_only: string[];
}

/** POST /api/v1/roles/members/sync のレスポンス */
export interface MemberListResponse {
	ok: boolean;
	guild_id: string;
	member_list: SyncedMembershipRow[];
	sub_user_list: SyncedMembershipRow[];
	admin_list: SyncedMembershipRow[];
	pre_member_list: SyncedMembershipRow[];
	obog_list: SyncedMembershipRow[];
	/** 書き込まない種別の差分。ロールが見つからない（環境変数が未設定の）種別は null */
	diff: Partial<Record<DiffOnlyMembershipType, MembershipDiff | null>>;
	/** Bot が操作できないロールの割当を Discord に合わせた結果。Bot の最上位ロールが分からず、合わせなかった場合は null（#239） */
	assignment_sync: { role_ids: string[]; added: number; removed: number } | null;
	/** 同期後も操作者が admin か。操作者の Discord ID が分からない場合は null（#210） */
	operator_is_admin: boolean | null;
}

/** 同期に失敗した理由。画面の文言はこの値から決める */
export type SyncMembersFailureReason = "unauthorized" | "forbidden" | "sync-failed";

export type SyncMembersResult =
	| { ok: true; data: MemberListResponse }
	| { ok: false; reason: SyncMembersFailureReason };

/** GET /api/v1/roles/lists のレスポンス */
export interface MemberListsData {
	member_list: MemberItem[];
	sub_user_list: MemberItem[];
	obog_list: MemberItem[];
	admin_list: MemberItem[];
	pre_member_list: MemberItem[];
}

export interface PreMember {
	discord_id: string;
	user_id: string | null;
	assigned_at: string | null;
	supabase_user_id: string | null;
	is_paid: boolean;
	discord_username?: string;
	discord_display_name?: string | null;
	/** 申請に結び付いた Discord アカウント（#347）だけに入る。結び付きがない人は null */
	name: string | null;
	/** 在学生向けフォームの申請だけに入る */
	student_number: string | null;
	form_type: string | null;
	join_status: "not_applied" | "completed";
	/** 本入会日。本入会を終えた人は assigned_at（仮入会日）が null になる */
	joined_at: string | null;
}

export interface AddMemberResponse {
	ok: boolean;
	data: {
		discord_id: string;
		added_to_member_list: boolean;
		created_at: string | null;
	};
}

/** 支払いの記録・取り消しの結果。code は Backend のエラーの種類（分からないときは null） */
export type PaymentResult = { ok: true } | { ok: false; code: string | null };

export interface PaymentHistoryItem {
	occurred_at: string;
	action: "recorded" | "canceled";
	/** 記録したときのメモ。取り消しの行では、取り消した記録のメモ */
	note: string | null;
	reason: string | null;
	/** 操作した管理者の Discord 名。取得できないときは null */
	actor_name: string | null;
}

export interface PaymentHistoryData {
	/** 操作中の管理者が、今の記録を取り消せるか */
	can_cancel: boolean;
	history: PaymentHistoryItem[];
}

/**
 * Discord からメンバーリストを同期
 *
 * 失敗は例外ではなく戻り値で返す。本番ビルドでは Server Action の例外の内容が伏せられ、
 * 画面で理由を区別できないため（#210）。応答本文（Backend のエラー詳細）は含めない。
 */
export async function syncMembers(): Promise<SyncMembersResult> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) {
		return { ok: false, reason: "unauthorized" };
	}

	try {
		const res = await fetch(`${BACKEND_URL}/api/v1/roles/members/sync`, {
			method: "POST",
			headers: { Authorization: authorization },
			cache: "no-store",
		});

		if (res.status === 401) return { ok: false, reason: "unauthorized" };
		if (res.status === 403) return { ok: false, reason: "forbidden" };
		if (!res.ok) return { ok: false, reason: "sync-failed" };

		return { ok: true, data: (await res.json()) as MemberListResponse };
	} catch {
		return { ok: false, reason: "sync-failed" };
	}
}

/**
 * メンバーリストを取得
 */
export async function getMembers(): Promise<MemberListsData> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) {
		throw new Error("unauthorized");
	}

	const res = await fetch(`${BACKEND_URL}/api/v1/roles/lists`, {
		headers: { Authorization: authorization },
		cache: "no-store",
	});

	if (res.status === 401 || res.status === 403) {
		throw new Error(`auth-error-${res.status}`);
	}

	if (!res.ok) {
		// 応答本文（Backend のエラー詳細）は含めない
		throw new Error(`fetch failed: ${res.status}`);
	}

	return (await res.json()) as MemberListsData;
}

/**
 * Pre-member list を取得（検索オプション付き）。今年度に本入会を終えた人も含む
 */
export async function getPreMemberList(search?: string): Promise<PreMember[]> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) {
		throw new Error("unauthorized");
	}

	const url = new URL("/api/v1/members/pre_member/list", BACKEND_URL);
	url.searchParams.append("include_joined", "true");
	if (search) {
		url.searchParams.append("search", search);
	}

	const res = await fetch(url.toString(), {
		method: "GET",
		headers: { Authorization: authorization },
		cache: "no-store",
	});

	if (res.status === 401 || res.status === 403) {
		throw new Error(`auth-error-${res.status}`);
	}

	if (!res.ok) {
		// 応答本文（Backend のエラー詳細）は含めない
		throw new Error(`fetch failed: ${res.status}`);
	}

	const data = await res.json();
	return data.data || [];
}

/**
 * Pre-member を member_list に追加
 */
export async function addMember(
	discordId: string,
	note?: string
): Promise<AddMemberResponse> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) {
		throw new Error("unauthorized");
	}

	const res = await fetch(`${BACKEND_URL}/api/v1/members/member/add`, {
		method: "POST",
		headers: {
			Authorization: authorization,
			"Content-Type": "application/json",
		},
		body: JSON.stringify({
			discord_id: discordId,
			note: note || null,
		}),
		cache: "no-store",
	});

	if (res.status === 401 || res.status === 403) {
		throw new Error(`auth-error-${res.status}`);
	}

	if (!res.ok) {
		// 応答本文（Backend のエラー詳細）は含めない
		throw new Error(`add failed: ${res.status}`);
	}

	return (await res.json()) as AddMemberResponse;
}

async function postPayment(path: "register" | "cancel", body: Record<string, string | null>): Promise<PaymentResult> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) {
		throw new Error("unauthorized");
	}

	const res = await fetch(`${BACKEND_URL}/api/v1/members/paid_invitation/${path}`, {
		method: "POST",
		headers: { Authorization: authorization, "Content-Type": "application/json" },
		body: JSON.stringify(body),
		cache: "no-store",
	});
	if (res.ok) return { ok: true };

	const error = (await res.json().catch(() => null)) as { detail?: { code?: unknown } } | null;
	const code = error?.detail?.code;
	return { ok: false, code: typeof code === "string" ? code : null };
}

/**
 * 入会費の支払いを記録する
 */
export async function registerPaidInvitation(discordId: string, note?: string): Promise<PaymentResult> {
	return postPayment("register", { discord_id: discordId, note: note || null });
}

/**
 * 入会費の支払い記録を取り消す（記録した管理者本人だけ）
 */
export async function cancelPaidInvitation(discordId: string, reason: string): Promise<PaymentResult> {
	return postPayment("cancel", { discord_id: discordId, reason });
}

/**
 * 入会費の支払いの記録と取り消しの履歴を取得する。取得できないときは null
 */
export async function getPaymentHistory(discordId: string): Promise<PaymentHistoryData | null> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) return null;

	try {
		const res = await fetch(
			`${BACKEND_URL}/api/v1/members/paid_invitation/${encodeURIComponent(discordId)}/history`,
			{ headers: { Authorization: authorization }, cache: "no-store" },
		);
		return res.ok ? ((await res.json()) as { data: PaymentHistoryData }).data : null;
	} catch {
		return null;
	}
}
