"use client";

import StudentProfileForm from "@/components/forms/StudentProfileForm";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { panel, panelTitle } from "@/components/site/siteStyles";
import { updateStudentProfile } from "@/actions/studentRegistration";
import { DisplayableError } from "@/lib/errorMessages";
import type { StudentProfile } from "@/types/join";

interface Props {
  initial?: StudentProfile | null;
}

export default function ProfileForm({ initial }: Props) {
  const handleSubmit = async (data: StudentProfile) => {
    const result = await updateStudentProfile(data);
    if (!result.ok) {
      throw new DisplayableError(result.error);
    }
    return { grade: result.data.grade };
  };

  return (
    <div className={`${panel} flex flex-col gap-5.5 lg:col-span-2`}>
      <h2 className={panelTitle}>個人情報入力</h2>

      <StudentProfileForm
        initialData={initial ?? null}
        hasExistingProfile={!!initial}
        onSubmit={handleSubmit}
        showGrade
        beforeActions={<PrivacyConsentNotice action="保存" />}
      />
    </div>
  );
}
