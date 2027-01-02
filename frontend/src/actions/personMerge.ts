// 役割: アカウントを変えた人の統合（#429）の Server Actions

"use server";

import { getBackendAuthorizationHeader } from "@/lib/backendAuth";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/** 統合の確認で見比べる、アカウントと本人の情報 */
export interface MergeAccount {
	discord_id: string;
	username: string | null;
	display_name: string | null;
	/** プロフィールの氏名。なければ申請の氏名 */
	name: string | null;
	student_number: string | null;
	membership_types: string[];
}

export interface FoundAccount extends MergeAccount {
	/** former は、別のアカウントに統合した前のアカウント */
	account_type: "main" | "sub" | "former";
	in_server: boolean;
}

export interface MergePayment {
	recorded_at: string;
	note: string | null;
}

export interface MergePreview {
	old: MergeAccount;
	new: MergeAccount;
	/** 統合した後の会員種別 */
	membership_type: string | null;
	/** 統合した後の人に結び付く記録の件数 */
	records: Record<"profile" | "payments" | "sub_accounts" | "join_requests" | "survey_responses" | "year_end_responses", number>;
	kept_payment: MergePayment | null;
	/** 両方に支払いがあるときに、取り消し済みになるほう */
	voided_payment: MergePayment | null;
	/** 中止になる理由。空なら実行できる */
	blockers: { code: string }[];
	/** 確認した内容を表す値。実行するときに、変わっていないかを Backend が確かめる */
	plan_token: string;
}

export type VerifiedBy = "university_mail" | "student_id_card";

/** 失敗したときの code は Backend のエラーの種類（分からないときは null） */
type Failure = { ok: false; code: string | null };

async function post<T>(path: string, body: unknown): Promise<({ ok: true } & T) | Failure> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) return { ok: false, code: null };

	try {
		const res = await fetch(`${BACKEND_URL}/api/v1/members/merge${path}`, {
			method: "POST",
			headers: { Authorization: authorization, "Content-Type": "application/json" },
			body: JSON.stringify(body),
			cache: "no-store",
		});
		if (res.ok) return { ...((await res.json()) as T), ok: true };
		const error = (await res.json().catch(() => null)) as { detail?: { code?: unknown } } | null;
		const code = error?.detail?.code;
		return { ok: false, code: typeof code === "string" ? code : null };
	} catch {
		return { ok: false, code: null };
	}
}

/** 学生番号・氏名・Discord 名・Discord ID で、アカウントを探す。サーバーを抜けた人も含む */
export async function searchMergeAccounts(query: string) {
	return post<{ accounts: FoundAccount[]; truncated: boolean }>("/search", { query });
}

/** 統合で行うことと、中止になる理由を取得する。何も変更しない */
export async function previewMerge(oldId: string, newId: string) {
	return post<MergePreview>("/preview", { old_discord_id: oldId, new_discord_id: newId });
}

/** 統合する。元に戻す機能はない */
export async function mergeAccounts(oldId: string, newId: string, planToken: string, verifiedBy: VerifiedBy) {
	return post<{ membership_type: string | null; payment_voided: boolean }>("", {
		old_discord_id: oldId,
		new_discord_id: newId,
		plan_token: planToken,
		verified_by: verifiedBy,
	});
}
