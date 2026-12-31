"use server";

import { backendFetch } from "@/lib/backendFetch";
import { getBackendAuthorizationHeader } from "@/lib/backendAuth";
import { type ActionResult, type StatusMessages, messageForStatus } from "@/lib/errorMessages";
import { errorCode } from "@/lib/subAccountMessages";

import type { EligibilityCheckResult, StudentProfile, SurveyApplicant, SurveyMatchResult } from "@/types/join";

/** 入会資格を確認する。未ログインのときは null を返す（送出したエラーの文言は本番環境では画面に渡らないため） */
export async function checkEligibility(): Promise<EligibilityCheckResult | null> {
  const headerResult = await getBackendAuthorizationHeader();
  if (!headerResult) {
    return null;
  }

  try {
    const response = await backendFetch("/api/v1/student/validate-eligibility", {
      method: "POST",
      headers: {
        "Authorization": headerResult,
        "Content-Type": "application/json",
      },
    });

    if (!response.ok) {
      throw new Error(`Failed to check eligibility: ${response.statusText}`);
    }

    return response.json();
  } catch {
    // If backend is unreachable, return a safe failure so the UI can render an informative message
    return {
      is_discord_linked: false,
      is_pre_member: false,
      is_paid: false,
      can_register: false,
      reason: "バックエンドに接続できません。管理者に連絡してください。",
    } as EligibilityCheckResult;
  }
}

export async function getStudentProfile(): Promise<StudentProfile | null> {
  const headerResult = await getBackendAuthorizationHeader();
  if (!headerResult) {
    return null;
  }

  try {
    const response = await backendFetch("/api/v1/student/profile", {
      method: "GET",
      headers: {
        "Authorization": headerResult,
      },
    });

    if (!response.ok) {
      return null;
    }

    return response.json();
  } catch {
    return null;
  }
}

// Backend のエラー文言は返さず、HTTP ステータスに応じた固定文言を返す（詳細は Backend のログで確認する）
const NOT_AUTHENTICATED_MESSAGE = "ログインの有効期限が切れました。再度ログインしてください。";
const NOT_ELIGIBLE_MESSAGE = "入会資格を確認できませんでした。仮入会の登録と入会費の支払いが完了しているか確認してください。";

const SEND_OTP_ERROR_MESSAGES: StatusMessages = {
  401: NOT_AUTHENTICATED_MESSAGE,
  403: NOT_ELIGIBLE_MESSAGE,
  422: "入力内容を確認してください。",
  429: "送信回数の上限に達しました。しばらく時間をおいてから再度お試しください。",
  default: "認証コードの送信に失敗しました。時間をおいて再度お試しください。",
};

const VERIFY_OTP_ERROR_MESSAGES: StatusMessages = {
  400: "認証コードが正しくないか、有効期限が切れています。",
  401: NOT_AUTHENTICATED_MESSAGE,
  403: NOT_ELIGIBLE_MESSAGE,
  409: "認証コードの確認が同時に行われています。しばらく待ってから再度お試しください。",
  429: "入力回数の上限に達しました。認証コードを再送信してください。",
  default: "認証に失敗しました。時間をおいて再度お試しください。",
};

// 409 の detail.code が student_number_taken のとき（#366）。入学年度の前の 409 と見分ける
const STUDENT_NUMBER_TAKEN_MESSAGE =
  "この学生番号は、別の Discord アカウントで登録されています。心当たりがない場合や、Discord アカウントを変えた場合は、管理者に連絡してください。";

const SUBMIT_PROFILE_ERROR_MESSAGES: StatusMessages = {
  400: "入力した学生番号でのメール認証が完了していません。認証コードを再送信して、もう一度認証してください。",
  401: NOT_AUTHENTICATED_MESSAGE,
  403: NOT_ELIGIBLE_MESSAGE,
  422: "入力内容を確認してください。",
  default: "プロフィールの保存に失敗しました。時間をおいて再度お試しください。",
};

// 登録済みの会員のプロフィール更新では、サブアカウントのときだけ 403 になる（#341）
const UPDATE_PROFILE_ERROR_MESSAGES: StatusMessages = {
  ...SUBMIT_PROFILE_ERROR_MESSAGES,
  403: "サブアカウントでは学生情報を登録できません。本アカウントでログインして登録・修正してください。",
  // 入学年度がまだ始まっていない学生番号に変えたとき（#359）
  409: "新しい学生番号は、入学する年度の 4 月 1 日から登録できます。4 月以降に、もう一度登録してください。",
};

const SURVEY_MATCH_ERROR_MESSAGES: StatusMessages = {
  401: NOT_AUTHENTICATED_MESSAGE,
  403: NOT_ELIGIBLE_MESSAGE,
  default: "アンケートの準備に失敗しました。",
};

/** status は Backend の HTTP ステータス。Backend に届かなかったときは付けない */
type BackendResult<T> = { ok: true; data: T } | { ok: false; error: string; status?: number };

async function postToBackend<T>(
  path: string,
  body: unknown,
  messages: StatusMessages,
): Promise<BackendResult<T>> {
  const headerResult = await getBackendAuthorizationHeader();
  if (!headerResult) {
    return { ok: false, error: NOT_AUTHENTICATED_MESSAGE };
  }

  try {
    const response = await backendFetch(path, {
      method: "POST",
      headers: {
        "Authorization": headerResult,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });

    if (!response.ok) {
      const taken = response.status === 409 && errorCode(await response.json().catch(() => null)) === "student_number_taken";
      const error = taken ? STUDENT_NUMBER_TAKEN_MESSAGE : messageForStatus(response.status, messages);
      return { ok: false, error, status: response.status };
    }

    return { ok: true, data: (await response.json()) as T };
  } catch {
    return { ok: false, error: messages.default };
  }
}

export async function sendOTP(
  studentNumber: string,
  name: string
): Promise<ActionResult<{ email_aoyama: string; expires_in_seconds: number }>> {
  return postToBackend(
    "/api/v1/student/otp/send",
    { student_number: studentNumber, name },
    SEND_OTP_ERROR_MESSAGES,
  );
}

export async function verifyOTP(code: string): Promise<ActionResult<{ verified: boolean }>> {
  return postToBackend("/api/v1/student/otp/verify", { code }, VERIFY_OTP_ERROR_MESSAGES);
}

type SaveProfileResult = BackendResult<{ profile_id: string; grade: number | null; message: string }>;

type UpdateProfileResult = Extract<SaveProfileResult, { ok: true }> | { ok: false; error: string; needsVerification: boolean };

/** 本入会フォーム（/join/member）から学生プロフィールを保存する */
export async function submitStudentProfile(data: StudentProfile): Promise<SaveProfileResult> {
  return saveStudentProfile(data, SUBMIT_PROFILE_ERROR_MESSAGES);
}

/** 登録済みの会員が /profile から学生プロフィールを保存する */
export async function updateStudentProfile(data: StudentProfile): Promise<UpdateProfileResult> {
  const result = await saveStudentProfile(data, UPDATE_PROFILE_ERROR_MESSAGES);
  // 登録済みの会員の保存が 400 になるのは、新しい学生番号のメール認証が済んでいないときだけ（#359）
  return result.ok ? result : { ok: false, error: result.error, needsVerification: result.status === 400 };
}

async function saveStudentProfile(data: StudentProfile, messages: StatusMessages): Promise<SaveProfileResult> {
  return postToBackend(
    "/api/v1/student/profile",
    {
      student_number: data.student_number,
      name: data.name,
      furigana: data.furigana,
      department: data.department,
      gender: data.gender || null,
      phone: data.phone,
      // 学年を選び直したときだけ送る（省略時の扱いは Backend の StudentProfileRequest を参照）
      ...(data.grade !== undefined && { grade: data.grade }),
    },
    messages,
  );
}

/** 本入会の申請者が仮入会のアンケートと照合できるか（補完の設問を表示するか）を確認する（#310） */
export async function matchProvisionalSurvey(applicant: SurveyApplicant): Promise<ActionResult<SurveyMatchResult>> {
  return postToBackend(
    "/api/v1/survey/match",
    {
      student_number: applicant.student_number,
      name: applicant.name,
      department: applicant.department,
    },
    SURVEY_MATCH_ERROR_MESSAGES,
  );
}
