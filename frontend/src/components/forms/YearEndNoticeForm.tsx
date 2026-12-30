"use client";

// 役割: 留年・休学、退学・転出の届け出のフォーム

import { useState } from "react";
import { CircleAlert, CircleCheck } from "lucide-react";
import { getOwnYearEnd, saveOwnYearEnd, type OwnYearEnd } from "@/actions/yearEnd";
import { alertError, alertNeutral, alertVerified, btnPrimary, btnSecondary, formActions } from "@/components/site/siteStyles";
import { ANSWER_LABELS, answerLabel, saveErrorMessage } from "@/lib/yearEndAnswer";
import { FieldBadge, choiceClass } from "./FormField";

type Notice = "stay" | "leave";
type AfterLeaving = "obog" | "withdraw";

const NOTICES = [
  { value: "stay", label: ANSWER_LABELS.stay, detail: "4 月からも今の学年のまま、会員を続けます。" },
  { value: "leave", label: ANSWER_LABELS.leave, detail: "本学に在籍しなくなります。" },
] as const;

const AFTER_LEAVING = [
  { value: "obog", label: "OB/OG として残る", detail: "Discord サーバーに残り、OB/OG のロールになります。" },
  { value: "withdraw", label: "退会する", detail: "会員をやめ、Discord サーバーからも抜けます。" },
] as const;

function Choices<T extends string>(props: {
  name: string;
  legend: string;
  options: readonly { value: T; label: string; detail: string }[];
  value: T | null;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="mb-2 flex items-center gap-2 text-sm font-semibold">
        {props.legend}
        <FieldBadge kind="required" />
      </legend>
      {props.options.map((option) => (
        <label key={option.value} className="flex min-h-11 cursor-pointer items-start gap-2.5 py-1.5">
          <input
            type="radio"
            name={props.name}
            required
            className={`${choiceClass} mt-1`}
            value={option.value}
            checked={props.value === option.value}
            onChange={() => props.onChange(option.value)}
          />
          <span className="flex flex-col">
            <span className="text-body">{option.label}</span>
            <span className="text-sm text-slate-600">{option.detail}</span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

type YearEndNoticeFormProps = {
  initial: Pick<OwnYearEnd, "answer" | "after_leaving" | "is_open">;
  /** 退学・転出だけを届け出る（/profile） */
  leaveOnly?: boolean;
};

export default function YearEndNoticeForm({ initial, leaveOnly = false }: YearEndNoticeFormProps) {
  const [saved, setSaved] = useState<Pick<OwnYearEnd, "answer" | "after_leaving">>(initial);
  const [selected, setNotice] = useState<Notice | null>(initial.answer === "stay" || initial.answer === "leave" ? initial.answer : null);
  const [afterLeaving, setAfterLeaving] = useState<AfterLeaving | null>(initial.after_leaving);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);

  const notice = leaveOnly ? "leave" : selected;
  // 受付期間の外で取り消せるのは、退学・転出の届け出だけ
  const cancellable = saved.answer === "leave" || (saved.answer !== null && initial.is_open);

  const save = async (answer: Notice | null) => {
    const after = answer === "leave" ? afterLeaving : null;
    setSending(true);
    setResult(null);
    const response = await saveOwnYearEnd(answer, after).catch(() => ({ ok: false as const, code: null }));
    // 締め切り後の取り消しでは、締め切りまでに出した回答に戻ることがある
    const restored = response.ok && answer === null ? await getOwnYearEnd().catch(() => null) : null;
    setSending(false);
    if (!response.ok) {
      setResult({ ok: false, message: saveErrorMessage(response.code) });
      return;
    }
    setSaved(restored ?? { answer, after_leaving: after });
    if (answer === null) {
      setNotice(null);
      setAfterLeaving(null);
    }
    setResult({ ok: true, message: answer === null ? "届け出を取り消しました。" : "届け出を受け付けました。" });
  };

  return (
    <form
      className="flex flex-col gap-5.5"
      onSubmit={(e) => {
        e.preventDefault();
        void save(notice);
      }}
    >
      {result && (
        <div role={result.ok ? "status" : "alert"} className={result.ok ? alertVerified : alertError}>
          {result.ok ? (
            <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          ) : (
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          )}
          {result.message}
        </div>
      )}
      {saved.answer && <p className={alertNeutral}>今の回答: {answerLabel(saved)}</p>}
      {!leaveOnly && <Choices name="year-end-notice" legend="届け出の内容" options={NOTICES} value={notice} onChange={setNotice} />}
      {notice === "leave" && (
        <Choices name="after-leaving" legend="今後について" options={AFTER_LEAVING} value={afterLeaving} onChange={setAfterLeaving} />
      )}
      <div className={formActions}>
        {cancellable ? (
          <button type="button" onClick={() => save(null)} disabled={sending} className={btnSecondary}>
            {saved.answer === "stay" || saved.answer === "leave" ? "届け出を取り消す" : "回答を取り消す"}
          </button>
        ) : (
          <span />
        )}
        <button type="submit" disabled={sending} className={btnPrimary}>
          {sending ? "送信中..." : "届け出る"}
        </button>
      </div>
    </form>
  );
}
