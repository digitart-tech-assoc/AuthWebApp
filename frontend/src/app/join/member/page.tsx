"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CircleAlert, LoaderCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import {
  checkEligibility,
  getStudentProfile,
  matchProvisionalSurvey,
} from "@/actions/studentRegistration";
import { DisplayableError, displayMessage, messageForStatus } from "@/lib/errorMessages";
import type {
  EligibilityCheckResult,
  StudentProfile,
  StudentProfileInput,
} from "@/types/join";
import StepLabel from "@/components/site/StepLabel";
import { alertError, panel, textLink } from "@/components/site/siteStyles";
import FormStep1Eligibility from "../_components/FormStep1Eligibility";
import FormStep2Input from "../_components/FormStep2Input";
import FormStep3Survey from "../_components/FormStep3Survey";
import FormStep4OTP from "../_components/FormStep4OTP";
import FormStep5Complete from "../_components/FormStep5Complete";
import StepList from "../_components/StepList";
import {
  MEMBER_SURVEY_VERSION,
  buildMemberSurveyAnswers,
  emptyMemberSurvey,
  visibleChoiceKeys,
} from "../_components/memberSurvey";

type FormStep = 1 | 2 | 3 | 4 | 5;

const STEPS = ["入会資格確認", "個人情報入力", "アンケート", "メール認証", "登録完了"] as const;

const SURVEY_SAVE_ERROR_MESSAGE = "アンケートの保存に失敗しました。時間をおいて再度お試しください。";

export default function JoinMemberPage() {
  const router = useRouter();
  const [currentStep, setCurrentStep] = useState<FormStep>(1);
  const [eligibility, setEligibility] = useState<EligibilityCheckResult | null>(null);
  const [existingProfile, setExistingProfile] = useState<StudentProfile | null>(null);
  const [formData, setFormData] = useState<StudentProfileInput>({
    student_number: "",
    name: "",
    furigana: "",
    department: "",
    gender: null,
    phone: "",
  });
  const [surveyDraft, setSurveyDraft] = useState(emptyMemberSurvey);
  // 仮入会のアンケートとの照合の結果。key は照合に使った入力値で、入力が変わったら照合し直す
  const [channelCheck, setChannelCheck] = useState<{ key: string; needs: boolean | null } | null>(null);
  const [surveySubmitting, setSurveySubmitting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function initialize() {
      try {
        const eligResult = await checkEligibility();
        if (!eligResult) {
          router.push("/login?callbackUrl=%2Fjoin%2Fmember");
          return;
        }
        setEligibility(eligResult);

        // Do not early-return on not-allowed; allow the eligibility component
        // to show detailed guidance (e.g. redirect to provisional form or contact).
        if (!eligResult.can_register) {
          setCurrentStep(1);
          setLoading(false);
          // keep `eligibility` populated and avoid setting `error` so the
          // `FormStep1Eligibility` component can render helpful guidance.
        } else {
          // allowed to proceed: fetch profile and continue
          try {
            const profile = await getStudentProfile();
            if (profile) {
              setExistingProfile(profile);
              setFormData({
                student_number: profile.student_number,
                name: profile.name,
                furigana: profile.furigana,
                department: profile.department,
                gender: profile.gender || null,
                phone: profile.phone,
              });
            }
          } catch {
            // ignore
          }

          setCurrentStep(2);
          setLoading(false);
        }

        // (profile fetching and step advancement handled above when allowed)
      } catch {
        setError("予期しないエラーが発生しました。時間をおいて再度お試しください。");
        setLoading(false);
      }
    }

    initialize();
  }, [router]);

  const handleStep1Continue = () => {
    if (eligibility?.can_register) {
      setCurrentStep(2);
      setError(null);
    }
  };

  const handleStep2Continue = (newFormData: StudentProfileInput) => {
    setFormData(newFormData);
    setCurrentStep(3);
    setError(null);

    const applicant = {
      student_number: newFormData.student_number,
      name: newFormData.name,
      department: newFormData.department,
    };
    const key = JSON.stringify(applicant);
    if (channelCheck?.key === key) return;
    setChannelCheck({ key, needs: null });
    matchProvisionalSurvey(applicant)
      // 照合できなかったとき（通信の失敗を含む）は、補完の設問を表示する
      .then((result) => (result.ok ? result.data.needs_channel_questions : true))
      .catch(() => true)
      .then((needs) => setChannelCheck((current) => (current?.key === key ? { key, needs } : current)));
  };

  const handleStep2Back = () => setCurrentStep(1);
  const handleStep3Back = () => setCurrentStep(2);
  const persistSurvey = async () => {
    try {
      const res = await fetch('/api/survey', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          version: MEMBER_SURVEY_VERSION,
          // 仮入会との照合に使う（Backend で照合し直す）。回答と一緒には保存されない
          student_number: formData.student_number,
          name: formData.name,
          department: formData.department,
          answers: buildMemberSurveyAnswers(surveyDraft, visibleChoiceKeys(channelCheck?.needs ?? true)),
        }),
      });
      if (!res.ok) {
        // Backend のエラー文言は表示せず、固定文言を使う
        throw new DisplayableError(messageForStatus(res.status, {
          401: "ログインの有効期限が切れました。再度ログインしてください。",
          default: SURVEY_SAVE_ERROR_MESSAGE,
        }));
      }
      return await res.json();
    } catch (err) {
      throw err;
    }
  };

  const handleStep3Complete = async () => {
    setError(null);
    setSurveySubmitting(true);
    try {
      await persistSurvey();
      setCurrentStep(4);
    } catch (err) {
      setError(displayMessage(err, SURVEY_SAVE_ERROR_MESSAGE));
    } finally {
      setSurveySubmitting(false);
    }
  };
  const handleStep4Back = () => setCurrentStep(3);
  const handleStep4Complete = () => { setCurrentStep(5); setError(null); };

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <StepLabel current={currentStep} total={STEPS.length} label={STEPS[currentStep - 1]} />
        <h1 className="text-3xl leading-snug font-bold">本入会フォーム</h1>
        <p className="text-body text-slate-700">入会費をお支払いいただいた方の、本会員登録のフォームです。</p>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-5.5 lg:col-span-2">
          {loading ? (
            <div role="status" className={`${panel} flex items-center gap-2.5 text-body text-slate-700`}>
              <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              読み込み中...
            </div>
          ) : (
            <>
              {currentStep === 1 && eligibility && (
                <FormStep1Eligibility eligibility={eligibility} onContinue={handleStep1Continue} />
              )}

              {currentStep === 2 && (
                <FormStep2Input initialData={formData} hasExistingProfile={!!existingProfile} onContinue={handleStep2Continue} onBack={handleStep2Back} />
              )}

              {currentStep === 3 && (
                <FormStep3Survey
                  draft={surveyDraft}
                  onChange={setSurveyDraft}
                  needsChannelQuestions={channelCheck?.needs ?? null}
                  submitting={surveySubmitting}
                  onComplete={handleStep3Complete}
                  onBack={handleStep3Back}
                />
              )}

              {currentStep === 4 && (
                <FormStep4OTP studentNumber={formData.student_number} name={formData.name} onComplete={handleStep4Complete} onBack={handleStep4Back} formData={formData} />
              )}

              {currentStep === 5 && (
                <FormStep5Complete studentNumber={formData.student_number} name={formData.name} />
              )}
            </>
          )}

          {error && (
            <div role="alert" className={alertError}>
              <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {error}
            </div>
          )}
        </div>

        <aside className="flex flex-col rounded-lg border border-slate-200 bg-white" aria-label="本入会について">
          <section className="flex flex-col gap-3 border-b border-slate-200 p-6">
            <h2 className="text-sm font-bold">手続きの流れ</h2>
            <StepList steps={STEPS} current={currentStep} />
          </section>
          <section className="flex flex-col gap-2 p-6">
            <h2 className="text-sm font-bold">ご質問・ご連絡</h2>
            <p className="text-sm leading-relaxed text-slate-700">
              {/* 入力中のフォームの内容を失わないよう、別タブで開く */}
              <Link href="/contact" target="_blank" rel="noreferrer" className={`${textLink} mr-1 text-slate-900`}>
                お問い合わせフォーム
              </Link>
              からお送りください。
            </p>
          </section>
        </aside>
      </div>
    </main>
  );
}
