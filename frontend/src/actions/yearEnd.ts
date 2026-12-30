// 役割: 進級・卒業の確認（#353）の Server Actions

"use server";

import { getBackendAuthorizationHeader } from "@/lib/backendAuth";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/** 卒業の対象・進級・管理者の確認が必要。確認を始める前の届け出では null */
export type YearEndKind = "graduating" | "continuing" | "review";
export type YearEndAnswer = "graduate" | "graduate_school" | "stay" | "leave" | "other";

export interface YearEndMember {
	discord_id: string;
	name: string | null;
	discord_name: string | null;
	student_number: string | null;
	grade: number | null;
	kind: YearEndKind | null;
	/** 確認を始めたときの学年 */
	grade_before: number | null;
	/** 未回答なら null */
	answer: YearEndAnswer | null;
	/** 退学・転出の後の扱い（answer が leave のときだけ） */
	after_leaving: "obog" | "withdraw" | null;
	answered_at: string | null;
	membership_types: string[];
}

/** 確認を始めた後に会員になり、対象に入っていない人 */
export interface UntargetedMember {
	discord_id: string;
	name: string | null;
	discord_name: string | null;
	student_number: string | null;
	grade: number | null;
	/** 会員になった日時 */
	member_since: string | null;
}

export interface YearEndOverview {
	fiscal_year: number;
	years: number[];
	can_start: boolean;
	round: { closes_on: string; started_at: string; is_open: boolean; posted: boolean } | null;
	members: YearEndMember[];
	untargeted: UntargetedMember[];
}

/** 失敗したときの code は Backend のエラーの種類（分からないときは null） */
export type YearEndResult = { ok: true } | { ok: false; code: string | null };

/** 年度の対象者と回答の一覧を取得する。取得できないときは null */
export async function getYearEndOverview(fiscalYear?: number): Promise<YearEndOverview | null> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) return null;

	const url = new URL("/api/v1/year-end", BACKEND_URL);
	if (fiscalYear) url.searchParams.set("fiscal_year", String(fiscalYear));
	try {
		const res = await fetch(url, { headers: { Authorization: authorization }, cache: "no-store" });
		return res.ok ? ((await res.json()) as YearEndOverview) : null;
	} catch {
		return null;
	}
}

async function postYearEnd(path: string, body: unknown): Promise<YearEndResult> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) return { ok: false, code: null };

	try {
		const res = await fetch(`${BACKEND_URL}/api/v1/year-end/${path}`, {
			method: "POST",
			headers: { Authorization: authorization, "Content-Type": "application/json" },
			body: JSON.stringify(body),
			cache: "no-store",
		});
		if (res.ok) return { ok: true };
		const error = (await res.json().catch(() => null)) as { detail?: { code?: unknown } } | null;
		const code = error?.detail?.code;
		return { ok: false, code: typeof code === "string" ? code : null };
	} catch {
		return { ok: false, code: null };
	}
}

/** 今の年度の確認を始める。closesOn は締め切りの日（YYYY-MM-DD） */
export async function startYearEnd(closesOn: string): Promise<YearEndResult> {
	return postYearEnd("start", { closes_on: closesOn });
}

/** 始めた確認のうち、まだ Discord に投稿していないものを投稿する */
export async function postYearEndToDiscord(): Promise<YearEndResult> {
	return postYearEnd("post", {});
}
