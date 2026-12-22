// 役割: ルート (/)。画面は持たず、認証コールバックか入会案内トップへ転送する

import { redirect } from "next/navigation";
import { resolveRootRedirect } from "./_components/rootRedirect";

type HomePageProps = {
  searchParams?:
    | { code?: string; next?: string }
    | Promise<{ code?: string; next?: string }>;
};

export default async function Home({ searchParams }: HomePageProps) {
  const params = await Promise.resolve(searchParams);
  redirect(resolveRootRedirect(params));
}
