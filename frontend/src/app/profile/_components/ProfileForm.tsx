"use client";

import { useState } from "react";
import StudentProfileForm from "@/components/forms/StudentProfileForm";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { panel, panelTitle } from "@/components/site/siteStyles";
import { updateStudentProfile } from "@/actions/studentRegistration";
import { DisplayableError } from "@/lib/errorMessages";
import type { StudentProfile } from "@/types/join";
import VerifyNumberModal from "./VerifyNumberModal";

interface Props {
  initial?: StudentProfile | null;
}

export default function ProfileForm({ initial }: Props) {
  // メール認証の途中の内容。finish に、認証できたかを渡すと保存の続きに進む
  const [verifying, setVerifying] = useState<{ data: StudentProfile; finish: (verified: boolean) => void } | null>(null);

  const handleSubmit = async (data: StudentProfile) => {
    let result = await updateStudentProfile(data);
    if (!result.ok && result.needsVerification) {
      const verified = await new Promise<boolean>((finish) => setVerifying({ data, finish }));
      setVerifying(null);
      if (!verified) {
        throw new DisplayableError("保存していません。学生番号を変更するには、新しい大学メールでの認証が必要です。");
      }
      result = await updateStudentProfile(data);
    }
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

      {verifying && (
        <VerifyNumberModal
          studentNumber={verifying.data.student_number}
          name={verifying.data.name}
          onVerified={() => verifying.finish(true)}
          onCancel={() => verifying.finish(false)}
        />
      )}
    </div>
  );
}
