"use client";

// 役割: 本入会フォームのステップ 3（任意のアンケート、版 2027-v1）。
// 仮入会のアンケートと照合できなかった人にだけ、補完の設問（探索手段・最初に知ったきっかけ）を表示する（#310）

import { useEffect, useRef } from "react";
import { LoaderCircle } from "lucide-react";
import { describedBy, FieldBadge, inputClass } from "@/components/forms/FormField";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { btnPrimary, btnSecondary, formActions, panel, panelTitle } from "@/components/site/siteStyles";
import SurveyQuestion, { OTHER } from "./SurveyQuestion";
import {
  FEEDBACK_MAX_LENGTH,
  FEEDBACK_QUESTION,
  MEMBER_QUESTIONS,
  hasMissingOther,
  visibleChoiceKeys,
  type MemberChoiceKey,
  type MemberSurveyDraft,
} from "./memberSurvey";
import { PROVISIONAL_QUESTIONS } from "./provisionalSurvey";

const OTHER_MAX_LENGTH = 200;
const FEEDBACK_ID = "member-survey-feedback";

interface Props {
  draft: MemberSurveyDraft;
  onChange: (next: MemberSurveyDraft) => void;
  /** 補完の設問を表示するか。照合の結果を待っている間は null */
  needsChannelQuestions: boolean | null;
  submitting: boolean;
  onBack: () => void;
  onComplete: () => void;
}

function questionFor(key: MemberChoiceKey) {
  return key in MEMBER_QUESTIONS
    ? MEMBER_QUESTIONS[key as keyof typeof MEMBER_QUESTIONS]
    : PROVISIONAL_QUESTIONS[key as keyof typeof PROVISIONAL_QUESTIONS];
}

/** 補完の設問の見出し。仮入会の設問の見出しは番号付きのため、ここで持つ */
const SUPPLEMENTARY_TITLES: Partial<Record<MemberChoiceKey, string>> = {
  circle_search_channels: "サークル探しに使ったもの",
  digitart_first_channel: "Digitartを最初に知ったきっかけ",
};

export default function FormStep3Survey({ draft, onChange, needsChannelQuestions, submitting, onBack, onComplete }: Props) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const loading = needsChannelQuestions === null;
  const visible = visibleChoiceKeys(needsChannelQuestions ?? false);
  const missingOther = hasMissingOther(draft, visible);

  useEffect(() => {
    window.scrollTo({ top: 0 });
    headingRef.current?.focus();
  }, []);

  const update = (key: MemberChoiceKey, value: Partial<MemberSurveyDraft["choices"][MemberChoiceKey]>) =>
    onChange({ ...draft, choices: { ...draft.choices, [key]: { ...draft.choices[key], ...value } } });

  return (
    <div className={`${panel} flex flex-col gap-7`}>
      <div className="flex flex-col gap-2">
        <h2 ref={headingRef} tabIndex={-1} className={`${panelTitle} flex items-center gap-2 focus:outline-none`}>
          アンケート
          <FieldBadge kind="optional" />
        </h2>
        <p className="text-sm leading-relaxed text-slate-700">
          活動や新歓の改善のために教えてください。答えたくない設問は飛ばして構いません。
        </p>
      </div>

      {loading ? (
        <div role="status" className="flex items-center gap-2.5 text-body text-slate-700">
          <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
          読み込み中...
        </div>
      ) : (
        <>
          {visible.map((key, index) => {
            const question = questionFor(key);
            const { choices, other } = draft.choices[key];
            return (
              <SurveyQuestion
                key={key}
                name={key}
                title={`${index + 1}. ${SUPPLEMENTARY_TITLES[key] ?? question.title}`}
                description={question.description}
                options={question.options}
                rule={question.rule}
                value={choices}
                onChange={(next) => update(key, { choices: next })}
                other={other}
                onOtherChange={(value) => update(key, { other: value })}
                otherMissing={choices.includes(OTHER) && other.trim() === ""}
                otherMaxLength={OTHER_MAX_LENGTH}
              />
            );
          })}

          <div className="flex flex-col">
            <label htmlFor={FEEDBACK_ID} className="flex flex-wrap items-center gap-2 text-body font-bold">
              {`${visible.length + 1}. ${FEEDBACK_QUESTION.title}`}
              <span className="rounded-sm border border-slate-400 px-1.5 text-xs font-medium text-slate-600">自由記述</span>
            </label>
            <p id={describedBy(FEEDBACK_ID)} className="mt-1 mb-3 text-sm text-slate-700">
              {FEEDBACK_QUESTION.description}（{FEEDBACK_MAX_LENGTH} 文字以内）
            </p>
            <textarea
              id={FEEDBACK_ID}
              className={`${inputClass} resize-y py-2.5`}
              rows={4}
              maxLength={FEEDBACK_MAX_LENGTH}
              aria-describedby={describedBy(FEEDBACK_ID)}
              value={draft.feedback}
              onChange={(e) => onChange({ ...draft, feedback: e.target.value })}
            />
          </div>
        </>
      )}

      <PrivacyConsentNotice action="次へ進む" />

      <div className={formActions}>
        <button type="button" onClick={onBack} className={btnSecondary}>← 戻る</button>
        <button type="button" onClick={onComplete} className={btnPrimary} disabled={loading || missingOther || submitting}>
          {submitting ? "保存中..." : "次へ"}
        </button>
      </div>
    </div>
  );
}
