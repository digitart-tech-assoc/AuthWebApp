"use client";

// 役割: 仮入会フォームのステップ 2（任意のアンケート）。回答は join_requests.metadata.survey に入れて送る（#309）

import { useEffect, useRef } from "react";
import SurveyQuestion from "@/app/join/_components/SurveyQuestion";
import {
  PROVISIONAL_QUESTIONS,
  hasMissingOther,
  type ProvisionalQuestionKey,
  type ProvisionalSurveyDraft,
} from "@/app/join/_components/provisionalSurvey";
import { FieldBadge } from "@/components/forms/FormField";
import { btnPrimary, btnSecondary, panel, panelTitle } from "@/components/site/siteStyles";

const OTHER_MAX_LENGTH = 200;

interface ProvisionalSurveyStepProps {
  draft: ProvisionalSurveyDraft;
  onChange: (next: ProvisionalSurveyDraft) => void;
  onBack: () => void;
  /** skipped: 「回答せずに進む」を押したとき true */
  onSubmit: (skipped: boolean) => void;
}

export default function ProvisionalSurveyStep({ draft, onChange, onBack, onSubmit }: ProvisionalSurveyStepProps) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const missingOther = hasMissingOther(draft);

  // 入力欄から切り替わったことを、スクリーンリーダーにも伝わるよう見出しへ移す
  useEffect(() => {
    window.scrollTo({ top: 0 });
    headingRef.current?.focus();
  }, []);

  const update = (key: ProvisionalQuestionKey, value: Partial<ProvisionalSurveyDraft[ProvisionalQuestionKey]>) =>
    onChange({ ...draft, [key]: { ...draft[key], ...value } });

  return (
    <div className={`${panel} flex flex-col gap-7`}>
      <div className="flex flex-col gap-2">
        <h2 ref={headingRef} tabIndex={-1} className={`${panelTitle} flex items-center gap-2 focus:outline-none`}>
          アンケート
          <FieldBadge kind="optional" />
        </h2>
        <p className="text-sm leading-relaxed text-slate-700">
          新歓の改善のために、4 問だけ教えてください（約 20 秒）。答えたくない設問は飛ばして構いません。
        </p>
      </div>

      {(Object.keys(PROVISIONAL_QUESTIONS) as ProvisionalQuestionKey[]).map((key) => {
        const question = PROVISIONAL_QUESTIONS[key];
        const { choices, other } = draft[key];
        return (
          <SurveyQuestion
            key={key}
            name={key}
            title={question.title}
            description={question.description}
            options={question.options}
            rule={question.rule}
            value={choices}
            onChange={(next) => update(key, { choices: next })}
            other={other}
            onOtherChange={(value) => update(key, { other: value })}
            otherMissing={choices.includes("その他") && other.trim() === ""}
            otherMaxLength={OTHER_MAX_LENGTH}
          />
        );
      })}

      <div className="flex flex-col-reverse justify-between gap-3 border-t border-slate-200 pt-5.5 sm:flex-row">
        <button type="button" onClick={onBack} className={btnSecondary}>
          ← 戻る
        </button>
        <div className="flex flex-col-reverse gap-3 sm:flex-row">
          <button type="button" onClick={() => onSubmit(true)} className={btnSecondary}>
            回答せずに進む
          </button>
          <button type="button" onClick={() => onSubmit(false)} className={btnPrimary} disabled={missingOther}>
            回答して認証コードを送信
          </button>
        </div>
      </div>
    </div>
  );
}
