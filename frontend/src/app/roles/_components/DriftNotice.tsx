// 役割: Discord で直接変更され、Discord へ送信すると失われるロールの注意（#323）。ロール管理と、進級・卒業の反映で使う

import { TriangleAlert } from "lucide-react";
import { alertCaution } from "@/components/site/siteStyles";
import type { Role, RoleDrift } from "@/types/roles";
import { summarizeDrift, type DriftItem } from "./roleDrift";

export type DriftState = RoleDrift | "loading" | "error";

function DriftGroup({ title, items }: { title: string; items: DriftItem[] }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-2 text-xs">
      <p>{title}</p>
      <ul className="m-0 ml-5 list-disc pl-0">
        {items.map((item) => (
          <li key={item.roleId}>
            <strong>{item.name}</strong>
            {item.details.map((detail) => (
              <div key={detail}>{detail}</div>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}

type Props = {
  drift: DriftState;
  /** Discord に送るロール。Discord で直接変更された値と比べる */
  nextRoles: readonly Role[];
  /** 変更が失われることと、残したい場合の操作 */
  guide: string;
  /** 確認できなかったときの説明 */
  failedGuide: string;
  className?: string;
};

export default function DriftNotice({ drift, nextRoles, guide, failedGuide, className = "" }: Props) {
  if (drift === "loading") {
    return <p role="status" className={`${className} text-sm text-slate-600`}>Discord で直接変更されたロールがないか確認しています...</p>;
  }
  const summary = drift === "error" ? null : summarizeDrift(drift, nextRoles);
  if (summary && summary.changed.length + summary.added.length + summary.removed.length === 0) return null;
  return (
    <div role="alert" className={`${alertCaution} ${className}`}>
      <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {summary ? (
        <div>
          <p className="font-bold">Discord で直接変更されたロールがあります</p>
          <p className="mt-1 text-xs">{guide}</p>
          <DriftGroup title="変更されたロール（Discord の値 → 保存後の値）" items={summary.changed} />
          <DriftGroup title="追加されたロール（Discord から削除されます）" items={summary.added} />
          <DriftGroup title="削除されたロール（Discord に作り直されます）" items={summary.removed} />
        </div>
      ) : (
        <div>
          <p className="font-bold">Discord で直接変更されたロールを確認できませんでした</p>
          <p className="mt-1 text-xs">{failedGuide}</p>
        </div>
      )}
    </div>
  );
}
