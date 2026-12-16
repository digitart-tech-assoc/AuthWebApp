"use client";

import { Info } from "lucide-react";
import StudentProfileForm from "@/components/forms/StudentProfileForm";
import { panel, panelTitle } from "@/components/site/siteStyles";
import type { StudentProfileInput } from "@/types/join";

interface FormStep2Props {
  initialData: StudentProfileInput;
  hasExistingProfile: boolean;
  onContinue: (data: StudentProfileInput) => void;
  onBack: () => void;
}

export default function FormStep2Input({
  initialData,
  hasExistingProfile,
  onContinue,
  onBack,
}: FormStep2Props) {
  const handleSubmit = async (data: StudentProfileInput) => {
    onContinue(data);
  };

  return (
    <div className={`${panel} flex flex-col gap-5.5`}>
      <h2 className={panelTitle}>個人情報入力</h2>

      {hasExistingProfile && (
        <div className="flex items-start gap-3 rounded-md border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          Pre-member として登録済みの情報を自動入力しました。変更があれば編集してください。
        </div>
      )}

      <StudentProfileForm initialData={initialData} hasExistingProfile={hasExistingProfile} onSubmit={handleSubmit} onBack={onBack} submitLabel={"続行 →"} />
    </div>
  );
}
