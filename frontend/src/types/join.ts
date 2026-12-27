// 入会・アンケート・学生プロファイル関連の共通型定義

/** POST /api/v1/survey/match の応答（#310）。仮入会の回答内容や氏名は含まない */
export interface SurveyMatchResult {
  matched: boolean;
  method: "email" | "name_department" | "none";
  /** 補完の設問（探索手段・最初に知ったきっかけ）を表示するか */
  needs_channel_questions: boolean;
}

/** 仮入会との照合に使う、本入会フォームで入力された値（Backend では保存しない） */
export interface SurveyApplicant {
  student_number: string;
  name: string;
  department: string;
}

export interface StudentProfile {
  student_number: string;
  name: string;
  furigana: string;
  department: string;
  gender: string | null;
  phone: string;
  email_aoyama: string;
  /** 学年。null は未設定。保存のときに省略すると、Backend が学生番号から計算するか、今の学年を保つ（#350） */
  grade?: number | null;
}

export type StudentProfileInput = Omit<StudentProfile, "email_aoyama">;

export interface EligibilityCheckResult {
  is_discord_linked: boolean;
  is_pre_member: boolean;
  is_paid: boolean;
  can_register: boolean;
  reason: string;
}
