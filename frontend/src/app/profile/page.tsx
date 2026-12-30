// 役割: プロフィール (/profile)

import type { Metadata } from "next";
import { createSupabaseServer } from "@/lib/supabase";
import { getBackendAuthorizationHeader } from "@/lib/backendAuth";
import { canEditStudentProfile, hasMemberPrivilege } from "@/lib/permissions";
import { getStudentProfile } from "@/actions/studentRegistration";
import { getSubAccounts } from "@/actions/subAccounts";
import { alertNeutral } from "@/components/site/siteStyles";
import ProfileForm from "./_components/ProfileForm";
import SubAccountPanel from "./_components/SubAccountPanel";
import LeaveNotice from "./_components/LeaveNotice";
import { getOwnYearEnd } from "@/actions/yearEnd";
import { redirect } from "next/navigation";

export const metadata: Metadata = {
  title: "プロフィール | Digitart サークル認証システム",
};

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

async function resolveRoleFromBackend(authorization: string): Promise<string> {
  try {
    const res = await fetch(`${BACKEND_URL}/api/v1/auth/me`, {
      headers: { Authorization: authorization },
      cache: "no-store",
    });
    if (res.ok) {
      const data = (await res.json()) as { app_role?: string };
      return data.app_role ?? "none";
    }
  } catch {
    // fallback
  }
  return "none";
}

export default async function ProfilePage() {
  const supabase = await createSupabaseServer();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  if (!user) {
    redirect(`/login?callbackUrl=%2Fprofile`);
  }

  const authorization = await getBackendAuthorizationHeader();
  if (!authorization) {
    redirect(`/login?callbackUrl=%2Fprofile`);
  }

  const role = await resolveRoleFromBackend(authorization);
  if (!hasMemberPrivilege(role)) {
    // not allowed
    redirect(`/login?callbackUrl=%2Fprofile`);
  }

  if (!canEditStudentProfile(role)) {
    return (
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
        <h1 className="text-3xl leading-snug font-bold">プロフィール</h1>
        <p className={alertNeutral}>
          サブアカウントでは学生情報を登録できません。学生情報の登録・修正は、本アカウントでログインして行ってください。
        </p>
      </main>
    );
  }

  // Fetch existing profile (may be null)
  const [profile, subAccounts, yearEnd] = await Promise.all([getStudentProfile(), getSubAccounts(), getOwnYearEnd()]);

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <h1 className="text-3xl leading-snug font-bold">プロフィール</h1>
        <p className="text-body text-slate-700">学生情報が未登録の場合はここで登録・修正してください。</p>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <ProfileForm initial={profile} />
        {/* OB/OG など、会員でない人には出さない */}
        {yearEnd?.is_member && <LeaveNotice initial={yearEnd} />}
        {subAccounts?.eligible && <SubAccountPanel list={subAccounts} />}
      </div>
    </main>
  );
}
