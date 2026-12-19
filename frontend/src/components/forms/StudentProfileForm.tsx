"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { CircleAlert, CircleCheck } from "lucide-react";
import StudentNumberInput from "@/components/forms/StudentNumberInput";
import NameInput from "@/components/forms/NameInput";
import FuriganaInput from "@/components/forms/FuriganaInput";
import DepartmentSelect from "@/components/forms/DepartmentSelect";
import GenderSelect from "@/components/forms/GenderSelect";
import PhoneInput, { normalizePhoneNumber } from "@/components/forms/PhoneInput";
import { alertError, alertVerified, btnPrimary, btnSecondary, formActions } from "@/components/site/siteStyles";
import { displayMessage } from "@/lib/errorMessages";
import { validateFullName, getDepartmentsFromStudentId, validateFurigana } from "@/lib/validation";
import type { StudentProfile } from "@/types/join";

interface Props {
  // Accept partial so caller doesn't need to include backend-only fields like `email_aoyama`.
  initialData?: Partial<StudentProfile> | null;
  hasExistingProfile?: boolean;
  onSubmit: (data: StudentProfile) => Promise<void> | void;
  onBack?: () => void;
  submitLabel?: string;
  beforeActions?: ReactNode;
}

export default function StudentProfileForm({ initialData, onSubmit, onBack, submitLabel = "保存", beforeActions }: Props) {
  const [formData, setFormData] = useState<StudentProfile>({
    student_number: initialData?.student_number ?? "",
    name: initialData?.name ?? "",
    furigana: initialData?.furigana ?? "",
    department: initialData?.department ?? "",
    gender: (initialData?.gender as string) ?? null,
    phone: initialData?.phone ?? "",
    // email_aoyama is populated by OTP send response; default to empty string here.
    email_aoyama: initialData?.email_aoyama ?? "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const messageRef = useRef<HTMLDivElement>(null);

  // 結果はフォームの上に出すため、保存ボタンを押した位置から見えないときは見える位置まで動かす
  useEffect(() => {
    if (message) messageRef.current?.scrollIntoView({ block: "center" });
  }, [message]);

  const validate = (data = formData): boolean => {
    const newErrors: Record<string, string> = {};

    // Backend の StudentProfileRequest.student_number と同じ形式
    if (!data.student_number.match(/^(?:[Aa]?\d{7}|[1234S][A-Za-z0-9]{7})$/)) {
      newErrors.student_number = "学生番号は8文字で有効な形式を入力してください";
    }

    if (!validateFullName(data.name)) {
      newErrors.name = "姓と名の間に半角スペースを入れてください";
    }

    if (!validateFurigana(data.furigana)) {
      newErrors.furigana = "フリガナはカタカナで、姓と名の間に半角スペースを入れてください";
    }

    if (data.department.trim().length === 0) {
      newErrors.department = "学部学科を選択してください";
    }

    if (!data.phone.match(/^\d{10,11}$/)) {
      newErrors.phone = "電話番号は10〜11桁の数字で入力してください";
    }

    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const normalizedFormData = {
      ...formData,
      department: formData.department.trim(),
      phone: normalizePhoneNumber(formData.phone),
    };
    setFormData(normalizedFormData);
    if (!validate(normalizedFormData)) return;
    try {
      setLoading(true);
      setMessage(null);
      await onSubmit(normalizedFormData);
      setMessage({ kind: "success", text: "保存しました" });
    } catch (err) {
      setMessage({ kind: "error", text: displayMessage(err, "保存に失敗しました。時間をおいて再度お試しください。") });
    } finally {
      setLoading(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-5.5" noValidate>
      {message && (
        <div ref={messageRef} role={message.kind === "error" ? "alert" : "status"} className={message.kind === "error" ? alertError : alertVerified}>
          {message.kind === "error" ? (
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          ) : (
            <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          )}
          {message.text}
        </div>
      )}

      <StudentNumberInput
        value={formData.student_number}
        onChange={(value) => {
          const newData = { ...formData, student_number: value };
          const autoDepts = getDepartmentsFromStudentId(value);
          if (autoDepts) {
            newData.department = autoDepts.length === 1 ? autoDepts[0] : newData.department;
          }
          setFormData(newData);
        }}
        error={errors.student_number}
      />

      <div className="grid items-start gap-5.5 sm:grid-cols-2">
        <NameInput value={formData.name} onChange={(v) => setFormData({ ...formData, name: v })} error={errors.name} />
        <FuriganaInput value={formData.furigana} onChange={(v) => setFormData({ ...formData, furigana: v })} error={errors.furigana} />
      </div>

      <DepartmentSelect
        value={formData.department}
        onChange={(v) => setFormData({ ...formData, department: v })}
        options={getDepartmentsFromStudentId(formData.student_number) || undefined}
        error={errors.department}
      />

      <div className="grid items-start gap-5.5 sm:grid-cols-2">
        <GenderSelect value={formData.gender} onChange={(v) => setFormData({ ...formData, gender: v })} />
        <PhoneInput value={formData.phone} onChange={(v) => setFormData({ ...formData, phone: v })} error={errors.phone} />
      </div>

      {beforeActions}

      <div className={formActions}>
        {onBack && (
          <button type="button" onClick={onBack} className={btnSecondary} disabled={loading}>
            ← 戻る
          </button>
        )}
        <button type="submit" className={`${btnPrimary} sm:ml-auto`} disabled={loading}>
          {loading ? "保存中..." : submitLabel}
        </button>
      </div>
    </form>
  );
}
