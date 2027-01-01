// 役割: 進級・卒業の確認（#353）の Server Actions

"use server";

import { getBackendAuthorizationHeader } from "@/lib/backendAuth";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/** 卒業の対象・進級・管理者の確認が必要。確認を始める前の届け出では null */
export type YearEndKind = "graduating" | "continuing" | "review";
export type YearEndAnswer = "graduate" | "graduate_school" | "stay" | "leave" | "other";

export type YearEndAction = "obog" | "grade_up" | "keep" | "manual" | "applied";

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
	/** 一括反映で行うこと。反映の対象にならない人（会員でなくなった人）は null */
	action: YearEndAction | null;
	/** 大学院に進学すると回答した会員が、まだ新しい学生番号を登録していない */
	needs_new_student_number: boolean;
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
	/** 反映する内容を表す値。確認した内容から変わっていないかを Backend が確かめる */
	plan_token: string;
}

/** 失敗したときの code は Backend のエラーの種類（分からないときは null）。discordId は、原因の人が分かるときだけ入る */
export type YearEndResult = { ok: true } | { ok: false; code: string | null; discordId?: string };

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

async function sendYearEnd(method: "POST" | "PUT", path: string, body: unknown): Promise<YearEndResult> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) return { ok: false, code: null };

	try {
		const res = await fetch(`${BACKEND_URL}/api/v1/year-end/${path}`, {
			method,
			headers: { Authorization: authorization, "Content-Type": "application/json" },
			body: JSON.stringify(body),
			cache: "no-store",
		});
		if (res.ok) return { ok: true };
		const error = (await res.json().catch(() => null)) as { detail?: { code?: unknown; discord_id?: unknown } } | null;
		const code = error?.detail?.code;
		const discordId = error?.detail?.discord_id;
		return {
			ok: false,
			code: typeof code === "string" ? code : null,
			discordId: typeof discordId === "string" ? discordId : undefined,
		};
	} catch {
		return { ok: false, code: null };
	}
}

/** 今の年度の確認を始める。closesOn は締め切りの日（YYYY-MM-DD） */
export async function startYearEnd(closesOn: string): Promise<YearEndResult> {
	return sendYearEnd("POST", "start", { closes_on: closesOn });
}

/** 始めた確認のうち、まだ Discord に投稿していないものを投稿する */
export async function postYearEndToDiscord(): Promise<YearEndResult> {
	return sendYearEnd("POST", "post", {});
}

export interface OwnYearEnd {
	fiscal_year: number;
	/** 会員（member）か。OB/OG とサブアカウントは届け出を出せない */
	is_member: boolean;
	closes_on: string | null;
	is_open: boolean;
	answer: YearEndAnswer | null;
	after_leaving: "obog" | "withdraw" | null;
}

/** 本人の回答と受付の状況を取得する。取得できないときは null */
export async function getOwnYearEnd(): Promise<OwnYearEnd | null> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) return null;
	try {
		const res = await fetch(`${BACKEND_URL}/api/v1/year-end/me`, { headers: { Authorization: authorization }, cache: "no-store" });
		return res.ok ? ((await res.json()) as OwnYearEnd) : null;
	} catch {
		return null;
	}
}

/** 本人の届け出を保存する。answer が null なら取り消す */
export async function saveOwnYearEnd(answer: "stay" | "leave" | null, afterLeaving: "obog" | "withdraw" | null): Promise<YearEndResult> {
	return sendYearEnd("PUT", "me", { answer, after_leaving: afterLeaving });
}

/** 退学・転出を届け出て、まだ会員のままの人の数（年度ごと）。取得できないときは空 */
export async function getPendingLeaves(): Promise<{ fiscal_year: number; count: number }[]> {
	const authorization = await getBackendAuthorizationHeader();
	if (!authorization) return [];
	try {
		const res = await fetch(`${BACKEND_URL}/api/v1/year-end/pending-leaves`, {
			headers: { Authorization: authorization },
			cache: "no-store",
		});
		return res.ok ? ((await res.json()) as { years: { fiscal_year: number; count: number }[] }).years : [];
	} catch {
		return [];
	}
}

/** 締め切った確認の回答を一括で反映する */
export async function applyYearEnd(fiscalYear: number, planToken: string): Promise<YearEndResult> {
	return sendYearEnd("POST", "apply", { fiscal_year: fiscalYear, plan_token: planToken });
}
