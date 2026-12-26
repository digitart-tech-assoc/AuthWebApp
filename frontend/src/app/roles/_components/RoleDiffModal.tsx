"use client";

import { useEffect, useState, type ReactNode } from "react";
import type { Role, RoleDiffData, RoleDrift } from "@/types/roles";
import { fetchPushPreview } from "@/lib/api/roles";
import { ArrowDownUp, Lock, Plus, TriangleAlert, Users, X, type LucideIcon } from "lucide-react";
import { alertCaution } from "@/components/site/siteStyles";
import ModalFrame from "@/components/site/ModalFrame";
import { summarizeDrift, type DriftItem } from "./roleDrift";
import { btnPrimary, btnSecondary, modalFooter, modalHeader, modalSubtitle, modalTitle } from "./roleStyles";

interface Props {
  diffData: RoleDiffData;
  /** これから保存するロール。Discord で直接変更された値と比べる */
  nextRoles: Role[];
  onClose: () => void;
  onConfirm: () => void;
}

const detailClass = "ml-3 text-xs text-slate-600";

type DiffSectionProps = {
  Icon: LucideIcon;
  title: string;
  /** 削除の項目。赤で示す */
  danger?: boolean;
  children: ReactNode;
};

function DiffSection({ Icon, title, danger = false, children }: DiffSectionProps) {
  return (
    <div className="mb-4">
      <h3 className={`mb-2 flex items-center gap-2 font-bold ${danger ? "text-red-700" : "text-heading"}`}>
        <Icon className="size-4 shrink-0" aria-hidden="true" />
        {title}
      </h3>
      <ul className="m-0 ml-5 list-disc pl-0">{children}</ul>
    </div>
  );
}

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

/** Discord で直接変更され、保存すると失われるロールを知らせる（#323） */
function DriftNotice({ drift, nextRoles }: { drift: RoleDrift | "loading" | "error"; nextRoles: Role[] }) {
  if (drift === "loading") {
    return <p role="status" className="mb-4 text-slate-600">Discord で直接変更されたロールがないか確認しています...</p>;
  }
  const summary = drift === "error" ? null : summarizeDrift(drift, nextRoles);
  if (summary && summary.changed.length + summary.added.length + summary.removed.length === 0) return null;
  return (
    <div role="alert" className={`${alertCaution} mb-4`}>
      <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {summary ? (
        <div>
          <p className="font-bold">Discord で直接変更されたロールがあります</p>
          <p className="mt-1 text-xs">
            保存すると、次の変更は失われます。残したい場合はキャンセルし、この画面で同じ内容に編集してから保存してください。
          </p>
          <DriftGroup title="変更されたロール（Discord の値 → 保存後の値）" items={summary.changed} />
          <DriftGroup title="追加されたロール（Discord から削除されます）" items={summary.added} />
          <DriftGroup title="削除されたロール（Discord に作り直されます）" items={summary.removed} />
        </div>
      ) : (
        <div>
          <p className="font-bold">Discord で直接変更されたロールを確認できませんでした</p>
          <p className="mt-1 text-xs">このまま保存すると、Discord で直接行われた変更が失われることがあります。</p>
        </div>
      )}
    </div>
  );
}

export default function RoleDiffModal({ diffData, nextRoles, onClose, onConfirm }: Props) {
  const [drift, setDrift] = useState<RoleDrift | "loading" | "error">("loading");
  useEffect(() => {
    let ignore = false;
    fetchPushPreview()
      .then((result) => { if (!ignore) setDrift(result); })
      .catch(() => { if (!ignore) setDrift("error"); });
    return () => { ignore = true; };
  }, []);

  const hasChanges =
    diffData.roleAdded.length > 0 ||
    diffData.memberAssigned.length > 0 ||
    diffData.permissionEdited.length > 0 ||
    diffData.orderChanged.length > 0 ||
    diffData.roleDeleted.length > 0 ||
    diffData.categoriesAdded.length > 0 ||
    diffData.categoriesDeleted.length > 0;

  const changesMembership = diffData.memberAssigned.some((change) => change.changesMembership);

  return (
    <ModalFrame onBackdropClick={onClose} size="xl" labelledBy="diff-title">
      <div className={`${modalHeader} border-b border-slate-200 pb-4`}>
        <div>
          <h2 id="diff-title" className={modalTitle}>変更内容の確認</h2>
          <p className={modalSubtitle}>以下の変更をDBに保存し、Discordへ同期します</p>
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5 text-sm text-slate-700">
        <DriftNotice drift={drift} nextRoles={nextRoles} />
        {hasChanges ? (
          <>
            {changesMembership && (
              <div role="alert" className={`${alertCaution} mb-4`}>
                <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <div>
                  <p className="font-bold">会員権限も変更されます</p>
                  <p className="mt-1 text-xs">
                    会員種別のロール（member・sub垢・OBOG・pre-member）の割当を変更すると、このアプリでの会員権限も同時に変わります。
                  </p>
                </div>
              </div>
            )}
            {diffData.roleAdded.length > 0 && (
              <DiffSection Icon={Plus} title={`ロールを追加（${diffData.roleAdded.length}件）`}>
                {diffData.roleAdded.map((item) => (
                  <li key={item.role.role_id}>
                    <strong>{item.role.name}</strong>
                    {item.memberCount > 0 && (
                      <div className={detailClass}>{item.memberCount}名割り当て</div>
                    )}
                  </li>
                ))}
              </DiffSection>
            )}

            {diffData.memberAssigned.length > 0 && (
              <DiffSection Icon={Users} title={`メンバーを割り当て（${diffData.memberAssigned.length}件）`}>
                {diffData.memberAssigned.map((change) => (
                  <li key={change.roleId}>
                    <strong>{change.roleName}</strong>
                    {change.changesMembership && (
                      <span className="ml-2 rounded-sm border border-amber-200 bg-amber-50 px-1.5 text-xs text-amber-800">会員権限も変更</span>
                    )}
                    {change.added.length > 0 && (
                      <div className={detailClass}>{change.added.length}名追加</div>
                    )}
                    {change.removed.length > 0 && (
                      <div className="ml-3 text-xs text-red-700">{change.removed.length}名削除</div>
                    )}
                  </li>
                ))}
              </DiffSection>
            )}

            {diffData.permissionEdited.length > 0 && (
              <DiffSection Icon={Lock} title={`権限を編集（${diffData.permissionEdited.length}件）`}>
                {diffData.permissionEdited.map((item) => (
                  <li key={item.roleId}>
                    <strong>{item.roleName}</strong>
                    <div className={detailClass}>
                      {item.oldPermissions} → {item.newPermissions}
                    </div>
                  </li>
                ))}
              </DiffSection>
            )}

            {diffData.orderChanged.length > 0 && (
              <DiffSection Icon={ArrowDownUp} title={`Discord での順番を変更（${diffData.orderChanged.length}件）`}>
                {diffData.orderChanged.map((item) => (
                  <li key={item.roleId}>
                    <strong>{item.roleName}</strong>
                    <div className={detailClass}>
                      上から {item.oldRank} 番目 → {item.newRank} 番目
                    </div>
                  </li>
                ))}
              </DiffSection>
            )}

            {diffData.roleDeleted.length > 0 && (
              <DiffSection Icon={X} danger title={`ロール削除（${diffData.roleDeleted.length}件）`}>
                {diffData.roleDeleted.map((r) => (
                  <li key={r.role_id}>{r.name}</li>
                ))}
              </DiffSection>
            )}

            {diffData.categoriesAdded.length > 0 && (
              <DiffSection Icon={Plus} title={`カテゴリ追加（${diffData.categoriesAdded.length}件）`}>
                {diffData.categoriesAdded.map((c) => (
                  <li key={c.id}>{c.name}</li>
                ))}
              </DiffSection>
            )}

            {diffData.categoriesDeleted.length > 0 && (
              <DiffSection Icon={X} danger title={`カテゴリ削除（${diffData.categoriesDeleted.length}件）`}>
                {diffData.categoriesDeleted.map((c) => (
                  <li key={c.id}>{c.name}</li>
                ))}
              </DiffSection>
            )}
          </>
        ) : (
          <p className="text-slate-600">変更がありません</p>
        )}
      </div>
      <div className={modalFooter}>
        <button type="button" className={btnSecondary} onClick={onClose}>
          キャンセル
        </button>
        <button type="button" className={btnPrimary} onClick={onConfirm} disabled={drift === "loading"}>
          保存してDiscordへ送信
        </button>
      </div>
    </ModalFrame>
  );
}
