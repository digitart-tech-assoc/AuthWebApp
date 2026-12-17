"use client";

import Link from "next/link";
import { useState } from "react";
import { CircleAlert, CircleCheck, LoaderCircle } from "lucide-react";
import OTPModal from "@/app/join/_components/OTPModal";
import { readStoredSrc } from "@/app/join/_components/joinSource";
import {
  buildProvisionalSurveyMetadata,
  emptyProvisionalSurvey,
  type ProvisionalSurveyMetadata,
} from "@/app/join/_components/provisionalSurvey";
import { useProvisionalStep } from "@/app/join/form/_components/ProvisionalStep";
import ProvisionalSurveyStep from "@/app/join/form/_components/ProvisionalSurveyStep";
import DepartmentCombobox from "@/components/forms/DepartmentCombobox";
import FormField, { describedBy, inputClass } from "@/components/forms/FormField";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { alertError, btnPrimary, btnSecondary, formActions, panel } from "@/components/site/siteStyles";
import { validateFullName } from "@/lib/validation";

const emailFormatValid = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);

/** ドメインの MX レコードを確認する。確認できなかったときは null */
async function checkEmailMx(domain: string): Promise<boolean | null> {
  try {
    const url = `https://cloudflare-dns.com/dns-query?name=${encodeURIComponent(domain)}&type=MX`;
    const res = await fetch(url, { headers: { Accept: "application/dns-json" } });
    if (!res.ok) return null;
    const json = await res.json();
    return Array.isArray(json.Answer) && json.Answer.length > 0;
  } catch {
    return null;
  }
}

function nameError(value: string): string {
  if (value.trim().length === 0) return "名前を入力してください";
  return "姓と名の間に半角スペースを入れてください（ミドルネームも許容）";
}

type ProspectiveStudentFormProps = {
  /** 受付期間内か。期間外は入力・送信できない状態で表示する */
  open: boolean;
};

export default function ProspectiveStudentForm({ open }: ProspectiveStudentFormProps) {
  const [year, setYear] = useState("");
  const [yearTouched, setYearTouched] = useState(false);
  const [name, setName] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [department, setDepartment] = useState("");
  const [departmentTouched, setDepartmentTouched] = useState(false);
  const [email, setEmail] = useState("");
  const [emailTouched, setEmailTouched] = useState(false);
  const [emailChecking, setEmailChecking] = useState(false);
  const [emailExists, setEmailExists] = useState<boolean | null>(null);
  const [confirmEmail, setConfirmEmail] = useState("");
  const [confirmEmailTouched, setConfirmEmailTouched] = useState(false);
  const [showOtp, setShowOtp] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [surveyDraft, setSurveyDraft] = useState(emptyProvisionalSurvey);
  const [survey, setSurvey] = useState<ProvisionalSurveyMetadata | null>(null);
  const [src, setSrc] = useState<string | null>(null);
  const { step, setStep } = useProvisionalStep();

  const isYearValid = /^[0-9]+$/.test(year);
  const isNameValid = validateFullName(name);
  const showYearError = yearTouched && !isYearValid;
  const showNameError = nameTouched && !isNameValid;
  const showEmailFormatError = emailTouched && !emailFormatValid(email);

  const emailError = showEmailFormatError
    ? "メールアドレスの形式が正しくありません"
    : emailExists === false
      ? "メールサーバーが見つかりません。ドメイン名を確認してください"
      : undefined;

  const confirmEmailError = !confirmEmailTouched
    ? undefined
    : confirmEmail !== email
      ? "メールアドレスが一致しません"
      : !emailFormatValid(confirmEmail)
        ? "確認用メールアドレスの形式が正しくありません"
        : undefined;

  async function validateEmail(value: string) {
    if (!emailFormatValid(value)) {
      setEmailExists(null);
      return;
    }
    const domain = value.split("@").slice(1).join("@");
    setEmailChecking(true);
    const hasMx = await checkEmailMx(domain);
    setEmailChecking(false);
    setEmailExists(hasMx);
  }

  function handleSubmit() {
    setFormError(null);
    setEmailTouched(true);
    setConfirmEmailTouched(true);
    if (!isNameValid) {
      setFormError("氏名は「姓<半角スペース>名」の形式で入力してください。");
      return;
    }
    if (!email || !confirmEmail) {
      setFormError("メールアドレスと確認用欄を入力してください。");
      return;
    }
    if (email !== confirmEmail) {
      setFormError("メールアドレスが一致しません。");
      return;
    }
    if (!isYearValid) {
      setYearTouched(true);
      setFormError("入学予定年度を半角数字で入力してください。");
      return;
    }
    if (!department) {
      setDepartmentTouched(true);
      setFormError("学部学科を選択してください。");
      return;
    }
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

  const emailHint = emailChecking ? (
    <span className="flex items-center gap-1.5">
      <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
      メールサーバーを確認中…
    </span>
  ) : emailExists === true ? (
    <span className="inline-flex items-center gap-1.5 rounded-sm border border-signal-line bg-signal-subtle px-2 py-0.5 font-semibold text-lime-800">
      <CircleCheck className="size-3.5" aria-hidden="true" />
      受信可能なドメインが見つかりました
    </span>
  ) : (
    <span>認証コードはこのアドレスに届きます。入力後にドメインのメールサーバーを検証します。</span>
  );

  if (step !== 1) {
    return (
      <>
        <ProvisionalSurveyStep draft={surveyDraft} onChange={setSurveyDraft} onBack={() => setStep(1)} onSubmit={handleSurveySubmit} />
        {showOtp && survey && (
          <OTPModal
            email={email}
            name={name}
            formType="prospective-student"
            metadata={{ year: Number(year), department, survey, ...(src ? { src } : {}) }}
            autoSend
            onClose={handleOtpClose}
          />
        )}
      </>
    );
  }

  return (
    <form
      className={`${panel} flex flex-col gap-5.5`}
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

      <fieldset disabled={!open} className="flex min-w-0 flex-col gap-5.5 disabled:opacity-60">
        <legend className="sr-only">基本情報</legend>
        <div className="grid gap-5.5 sm:grid-cols-2">
          <FormField
            id="prospective-year"
            label="入学予定年度"
            required
            hint="半角数字で入力してください（例：2027）。"
            error={showYearError ? "入学予定年度を半角数字で入力してください（例：2027）" : undefined}
          >
            <div className="flex items-center gap-2.5">
              <input
                id="prospective-year"
                className={`${inputClass} h-11 max-w-32`}
                placeholder="例：2027"
                inputMode="numeric"
                value={year}
                onChange={(e) => setYear(e.target.value)}
                onBlur={() => setYearTouched(true)}
                required
                aria-invalid={showYearError}
                aria-describedby={describedBy("prospective-year")}
              />
              <span className="shrink-0 text-sm text-slate-700">年度 入学</span>
            </div>
          </FormField>

          <FormField
            id="prospective-name"
            label="氏名"
            required
            hint="姓と名の間に半角スペースを入れてください。"
            error={showNameError ? nameError(name) : undefined}
          >
            <input
              id="prospective-name"
              className={`${inputClass} h-11`}
              placeholder="例：山田 花子"
              autoComplete="name"
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                setNameTouched(true);
              }}
              required
              aria-invalid={showNameError}
              aria-describedby={describedBy("prospective-name")}
            />
          </FormField>
        </div>

        <DepartmentCombobox
          id="prospective-department"
          value={department}
          onChange={setDepartment}
          onBlur={() => setDepartmentTouched(true)}
          error={departmentTouched && !department ? "学部学科を候補から選んでください" : undefined}
        />

        <FormField id="prospective-email" label="メールアドレス" required hint={emailHint} error={emailError}>
          <input
            id="prospective-email"
            type="email"
            inputMode="email"
            autoComplete="email"
            className={`${inputClass} h-11`}
            placeholder="例：example@mail.com"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              setEmailExists(null);
            }}
            onBlur={() => {
              setEmailTouched(true);
              void validateEmail(email);
            }}
            required
            aria-invalid={showEmailFormatError}
            aria-describedby={describedBy("prospective-email")}
          />
        </FormField>

        <FormField
          id="prospective-email-confirm"
          label="メールアドレス（確認）"
          required
          hint="上と同じメールアドレスを入力してください。"
          error={confirmEmailError}
        >
          <input
            id="prospective-email-confirm"
            type="email"
            inputMode="email"
            autoComplete="email"
            className={`${inputClass} h-11`}
            placeholder="確認のため再入力してください"
            value={confirmEmail}
            onChange={(e) => setConfirmEmail(e.target.value)}
            onBlur={() => setConfirmEmailTouched(true)}
            required
            aria-invalid={Boolean(confirmEmailError)}
            aria-describedby={describedBy("prospective-email-confirm")}
          />
        </FormField>
      </fieldset>

      <PrivacyConsentNotice />

      <div className={formActions}>
        <Link href="/join/form" className={btnSecondary}>
          区分選択に戻る
        </Link>
        <button type="submit" className={btnPrimary} disabled={!open || !isNameValid || !email || !confirmEmail || !isYearValid || !department}>
          次へ
        </button>
      </div>
    </form>
  );
}
