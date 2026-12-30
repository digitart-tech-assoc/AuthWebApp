// 役割: サブアカウントの招待の確認と登録 (/sub-account)

import type { Metadata } from "next";
import { createSupabaseServer } from "@/lib/supabase";
import InviteConfirm from "./_components/InviteConfirm";

export const metadata: Metadata = {
  title: "サブアカウントの登録 | Digitart サークル認証システム",
};

export default async function SubAccountPage() {
  const supabase = await createSupabaseServer();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col items-center px-6 pt-12 pb-18 sm:pt-18">
      <div className="w-full max-w-110 rounded-lg border border-slate-200 bg-white">
        <div className="flex flex-col gap-2 border-b border-slate-200 p-6 sm:p-8">
          <h1 className="text-3xl leading-snug font-bold">サブアカウントの登録</h1>
          <p className="text-body text-slate-700">招待した人のサブアカウントとして登録します。</p>
        </div>
        <div className="flex flex-col gap-5 p-6 sm:p-8">
          <InviteConfirm
            isLoggedIn={!!user}
            accountName={user?.user_metadata?.full_name ?? user?.user_metadata?.name ?? null}
          />
        </div>
      </div>
    </main>
  );
}
