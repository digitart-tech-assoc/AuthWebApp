"use client";

import Link from "next/link";
import { useState } from "react";
import { CircleAlert, Lock } from "lucide-react";
import OTPModal from "@/app/join/_components/OTPModal";
import { readStoredSrc } from "@/app/join/_components/joinSource";
import {
  buildProvisionalSurveyMetadata,
  emptyProvisionalSurvey,
  type ProvisionalSurveyMetadata,
} from "@/app/join/_components/provisionalSurvey";
import { useProvisionalStep } from "@/app/join/form/_components/ProvisionalStep";
import ProvisionalSurveyStep from "@/app/join/form/_components/ProvisionalSurveyStep";
import FormField, { describedBy, inputClass } from "@/components/forms/FormField";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { alertError, btnPrimary, btnSecondary } from "@/components/site/siteStyles";
import { validateFullName } from "@/lib/validation";

const STUDENT_ID_PATTERN = /^[1234S][A-Za-z0-9]{7}$/;

function buildAoyamaEmail(studentId: string): string {
  // 1: 学部 / 2: 短期大学（推定） / 3: 修士・博士前期 / 4: 博士・博士後期 / S: 専門職大学院
  const headMap: Record<string, string> = {
    "1": "a",
    "2": "b",
    "3": "c",
    "4": "d",
    S: "s",
  };

  const normalized = studentId.trim();
  const first = normalized.charAt(0).toUpperCase();
  const tail = normalized.slice(1).toLowerCase();
  const prefix = headMap[first];

  if (!prefix) {
    return "";
  }

  return `${prefix}${tail}@aoyama.ac.jp`;
}

function nameError(value: string): string | undefined {
  if (value.trim().length === 0) return "名前を入力してください";
  if (!validateFullName(value)) return "姓と名の間に半角スペースを入れてください（ミドルネームも許容）";
  return undefined;
}

export default function AoyamaStudentForm() {
  const [studentId, setStudentId] = useState("");
  const [name, setName] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [showOtp, setShowOtp] = useState(false);
  const [otpEmail, setOtpEmail] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [surveyDraft, setSurveyDraft] = useState(emptyProvisionalSurvey);
  const [survey, setSurvey] = useState<ProvisionalSurveyMetadata | null>(null);
  const [src, setSrc] = useState<string | null>(null);
  const { step, setStep } = useProvisionalStep();

  const normalizedStudentId = studentId.trim();
  const isStudentIdValid = STUDENT_ID_PATTERN.test(normalizedStudentId.toUpperCase());
  const autoCompletedEmail = isStudentIdValid ? buildAoyamaEmail(normalizedStudentId) : "";
  const isNameValid = validateFullName(name);
  const showNameError = nameTouched && !isNameValid;
  const showStudentIdError = normalizedStudentId.length > 0 && !isStudentIdValid;

  function handleSubmit() {
    setFormError(null);
    if (!isNameValid) {
      setFormError("氏名は「姓<半角スペース>名」の形式で入力してください。");
      return;
    }
    if (!isStudentIdValid) {
      setFormError("学生番号が正しくありません。");
      return;
    }
    if (!autoCompletedEmail) {
      setFormError("自動補完されたメールアドレスが生成できません。");
      return;
    }
    setOtpEmail(autoCompletedEmail);
    setStep(2);
  }

  function handleSurveySubmit(skipped: boolean) {
    setSurvey(buildProvisionalSurveyMetadata(surveyDraft, skipped));
    setSrc(readStoredSrc());
    setStep(3);
    setShowOtp(true);
  }

  function handleOtpClose() {
    setShowOtp(false);
    setStep(2);
  }

  if (step !== 1) {
    return (
      <>
        <ProvisionalSurveyStep draft={surveyDraft} onChange={setSurveyDraft} onBack={() => setStep(1)} onSubmit={handleSurveySubmit} />
        {showOtp && survey && (
          <OTPModal
            email={otpEmail}
            name={name}
            formType="aoyama-student"
            metadata={{ student_id: normalizedStudentId.toUpperCase(), survey, ...(src ? { src } : {}) }}
            autoSend
            onClose={handleOtpClose}
          />
        )}
      </>
    );
  }

  return (
    <form
      className="flex min-w-0 flex-col gap-5.5 rounded-lg border border-slate-200 bg-white p-6 sm:p-8"
      onSubmit={(e) => {
        e.preventDefault();
        handleSubmit();
      }}
      noValidate
    >
      {formError && (
        <div role="alert" className={alertError}>
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {formError}
        </div>
      )}

      <FormField id="join-name" label="氏名" required error={showNameError ? nameError(name) : undefined}>
        <input
          id="join-name"
          className={`${inputClass} h-11`}
          placeholder="例：山田 太郎"
          autoComplete="name"
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            setNameTouched(true);
          }}
          required
          aria-invalid={showNameError}
          aria-describedby={showNameError ? describedBy("join-name") : undefined}
        />
      </FormField>

      <FormField
        id="join-student-number"
        label="学生番号"
        required
        hint="正しい形式で入力すると、メールアドレスが自動で表示されます。"
        error={
          showStudentIdError ? "先頭が 1 / 2 / 3 / 4 / S で、全8文字の英数字で入力してください。" : undefined
        }
      >
        <input
          id="join-student-number"
          className={`${inputClass} h-11`}
          placeholder="例：1A234567"
          value={studentId}
          onChange={(e) => setStudentId(e.target.value.toUpperCase())}
          required
          aria-invalid={showStudentIdError}
          aria-describedby={describedBy("join-student-number")}
        />
      </FormField>

      <FormField id="join-email" label="メールアドレス" autoFilled hint="認証コードはこのアドレスに届きます。">
        {/* 編集できる欄に見えないよう、入力欄ではなく計算結果の表示（output）にする */}
        <output
          id="join-email"
          htmlFor="join-student-number"
          className="flex min-h-11 items-center gap-2.5 rounded-md bg-slate-100 px-3 py-2 text-body"
          aria-describedby={describedBy("join-email")}
        >
          <Lock className="size-4 shrink-0 text-slate-500" aria-hidden="true" />
          {autoCompletedEmail ? (
            <span className="min-w-0 break-all">{autoCompletedEmail}</span>
          ) : (
            <span className="text-slate-600">学生番号を入力すると表示されます</span>
          )}
        </output>
      </FormField>

      <PrivacyConsentNotice />

      <div className="flex flex-col-reverse justify-between gap-3 border-t border-slate-200 pt-5.5 sm:flex-row">
        <Link href="/join/form" className={btnSecondary}>
          区分選択に戻る
        </Link>
        <button type="submit" className={btnPrimary} disabled={!isNameValid || !isStudentIdValid || !autoCompletedEmail}>
          次へ
        </button>
      </div>
    </form>
  );
}
