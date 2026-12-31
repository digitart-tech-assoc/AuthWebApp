// 役割: ロールメンバー管理モーダル（付与・削除）

"use client";

import { useState, useMemo } from "react";
import Image from "next/image";
import { Lock, X } from "lucide-react";
import { choiceClass } from "@/components/forms/FormField";
import ModalFrame from "@/components/site/ModalFrame";
import { btnDanger, btnPrimary, btnSecondary, modalCloseBtn, modalHeader, modalSubtitle, modalTitle, tagNeutral, textInput } from "./roleStyles";

import type { SubAccountOwners } from "./subAccountOwners";
import type { Member } from "@/types/roles";
export type { Member };

type Props = {
  roleName: string;
  roleId: string;
  allMembers: Member[];
  /** 現在このロールを持つメンバーのuser_idセット */
  currentMemberIds: string[];
  isLocked?: boolean;
  /** trueの場合：閉覧のみ（付与・削除ボタン非表示） */
  readOnly?: boolean;
  /** sub垢 のロールのときだけ渡す。付与する人ごとに持ち主を選ばせる（#364） */
  ownerSelection?: {
    candidates: Member[];
    /** 保存済みの割当。ここにいる人は新しいサブアカウントではないため、持ち主を選ばせない */
    savedMemberIds: string[];
    /** 選択済みで、まだ保存していない持ち主 */
    selected: SubAccountOwners;
  };
  onCommit: (add: string[], remove: string[], owners: SubAccountOwners) => void;
  onClose: () => void;
};

type Screen = "list" | "grant" | "owner" | "revoke";

const headerClass = `${modalHeader} border-b border-slate-200 pb-3`;
const searchWrapClass = "shrink-0 px-4 pt-3 pb-2";
const memberListClass = "min-h-0 flex-1 overflow-y-auto px-2 py-1.5";
const memberRowBaseClass =
  "flex min-h-11 select-none items-center gap-2.5 rounded-md px-2.5 py-2 transition-colors duration-150";
const memberRowClass = `${memberRowBaseClass} cursor-pointer hover:bg-slate-100`;
const memberRowDisabledClass = `${memberRowBaseClass} cursor-default opacity-50`;
const checkboxClass = `${choiceClass} cursor-pointer disabled:cursor-default`;
const memberNameClass = "min-w-0 flex-1 truncate text-sm font-medium";
// 一覧領域の中央に表示する（モーダルの高さは固定のため、0 件でも領域は縮まない）
const emptyClass = "flex h-full items-center justify-center py-6 text-center text-sm text-slate-600";
const footerClass =
  "flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-6 py-4";
const lockedMsgClass = "inline-flex items-center gap-1 text-xs font-medium text-slate-600";

const UNKNOWN_MEMBER_LABEL = "未取得のユーザー";

/** guild_members に未保存のユーザー（名前・アイコンを取得できていない）の表示用データ */
function unknownMember(userId: string): Member {
  return { user_id: userId, username: "", display_name: UNKNOWN_MEMBER_LABEL, avatar: null };
}

function MemberAvatar({ member }: { member: Member }) {
  const avatarUrl = member.avatar
    ? `https://cdn.discordapp.com/avatars/${member.user_id}/${member.avatar}.webp?size=32`
    : `https://cdn.discordapp.com/embed/avatars/${Number(member.user_id) % 5}.png`;
  return (
    <Image
      src={avatarUrl}
      alt={member.display_name || member.username}
      className="size-8 shrink-0 rounded-full object-cover"
      width={32}
      height={32}
      unoptimized
      onError={(e) => {
        (e.target as HTMLImageElement).src = `https://cdn.discordapp.com/embed/avatars/0.png`;
      }}
    />
  );
}

export default function RoleMemberModal({
  roleName,
  allMembers,
  currentMemberIds,
  isLocked,
  readOnly = false,
  ownerSelection,
  onCommit,
  onClose,
}: Props) {
  const [screen, setScreen] = useState<Screen>("list");
  // ローカルの付与済みセット（コミットするまで反映しない）
  const [localMemberIds, setLocalMemberIds] = useState<Set<string>>(
    new Set(currentMemberIds)
  );
  const [selectedForGrant, setSelectedForGrant] = useState<Set<string>>(new Set());
  const [selectedForRevoke, setSelectedForRevoke] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
  // この画面で確定した持ち主と、選択中の持ち主
  const [owners, setOwners] = useState<SubAccountOwners>({});
  const [draftOwners, setDraftOwners] = useState<SubAccountOwners>({});
  // 持ち主を選んでいる人の番号（1 人ずつ順に選ぶ）
  const [ownerStep, setOwnerStep] = useState(0);

  // 割り当てを基準にする。guild_members に未保存のユーザーも表示・削除できるよう、末尾に代替表示で加える
  const currentMembers = useMemo(() => {
    const known = allMembers.filter((m) => localMemberIds.has(m.user_id));
    const knownIds = new Set(known.map((m) => m.user_id));
    const unknown = [...localMemberIds].filter((id) => !knownIds.has(id)).map(unknownMember);
    return [...known, ...unknown];
  }, [allMembers, localMemberIds]);

  const filteredAll = useMemo(() => {
    const q = search.toLowerCase();
    return allMembers.filter(
      (m) =>
        (m.display_name ?? m.username).toLowerCase().includes(q) ||
        m.username.toLowerCase().includes(q)
    );
  }, [allMembers, search]);

  function confirmGrant() {
    setLocalMemberIds((prev) => {
      const next = new Set(prev);
      selectedForGrant.forEach((id) => next.add(id));
      return next;
    });
    setOwners((prev) => ({ ...prev, ...draftOwners }));
    setDraftOwners({});
    setSelectedForGrant(new Set());
    setScreen("list");
  }

  // 新しくサブアカウントになる人だけ、持ち主を選ぶ
  const savedMemberIds = new Set(ownerSelection?.savedMemberIds);
  const ownerTargets = ownerSelection
    ? allMembers.filter((m) => selectedForGrant.has(m.user_id) && !savedMemberIds.has(m.user_id))
    : [];

  function submitGrant() {
    if (ownerTargets.length === 0) {
      confirmGrant();
      return;
    }
    setDraftOwners({});
    moveToOwnerStep(0);
    setScreen("owner");
  }

  function moveToOwnerStep(step: number) {
    setSearch("");
    setOwnerStep(step);
  }

  function confirmRevoke() {
    setLocalMemberIds((prev) => {
      const next = new Set(prev);
      selectedForRevoke.forEach((id) => next.delete(id));
      return next;
    });
    setSelectedForRevoke(new Set());
    setScreen("list");
  }

  function handleCommit() {
    const original = new Set(currentMemberIds);
    const add = [...localMemberIds].filter((id) => !original.has(id));
    const remove = [...original].filter((id) => !localMemberIds.has(id));
    onCommit(add, remove, pendingOwners);
  }

  const pendingOwners = Object.fromEntries(Object.entries(owners).filter(([id]) => localMemberIds.has(id)));
  const hasChanges =
    // 付け直して持ち主だけを変えた場合も、確定できるようにする
    Object.keys(pendingOwners).length > 0 ||
    JSON.stringify([...localMemberIds].sort()) !== JSON.stringify([...currentMemberIds].sort());

  // ── Screen: 付与相手を選ぶ ──
  if (screen === "grant") {
    return (
      <ModalFrame onBackdropClick={() => setScreen("list")} fixedHeight labelledBy="role-member-title">
        <div className={headerClass}>
          <h2 id="role-member-title" className={modalTitle}>ロールを付与するメンバーを選択</h2>
          <button type="button" className={modalCloseBtn} onClick={() => setScreen("list")} aria-label="閉じる">
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>
        <div className={searchWrapClass}>
          <input
            className={textInput}
            aria-label="名前で検索"
            placeholder="名前で検索..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className={memberListClass}>
          {filteredAll.length === 0 && (
            <p className={emptyClass}>該当するメンバーが見つかりません</p>
          )}
          {filteredAll.map((m) => {
            const alreadyHas = localMemberIds.has(m.user_id);
            const checked = selectedForGrant.has(m.user_id);
            return (
              <label
                key={m.user_id}
                className={alreadyHas ? memberRowDisabledClass : memberRowClass}
              >
                <input
                  type="checkbox"
                  className={checkboxClass}
                  disabled={alreadyHas}
                  checked={checked}
                  onChange={() => {
                    if (alreadyHas) return;
                    setSelectedForGrant((prev) => {
                      const next = new Set(prev);
                      if (next.has(m.user_id)) next.delete(m.user_id);
                      else next.add(m.user_id);
                      return next;
                    });
                  }}
                />
                <MemberAvatar member={m} />
                <span className={memberNameClass}>{m.display_name || m.username}</span>
                {alreadyHas && <span className={tagNeutral}>付与済</span>}
              </label>
            );
          })}
        </div>
        <div className={footerClass}>
          <button type="button" className={btnSecondary} onClick={() => setScreen("list")}>
            戻る
          </button>
          <button
            type="button"
            className={btnPrimary}
            onClick={submitGrant}
            disabled={selectedForGrant.size === 0}
          >
            {ownerTargets.length > 0 ? "持ち主を選ぶ" : "決定"} ({selectedForGrant.size}名)
          </button>
        </div>
      </ModalFrame>
    );
  }

  // ── Screen: サブアカウントの持ち主を選ぶ ──
  const ownerTarget = ownerTargets[ownerStep];
  if (screen === "owner" && ownerSelection && ownerTarget) {
    const candidateIds = new Set(ownerSelection.candidates.map((m) => m.user_id));
    const candidates = filteredAll.filter((m) => candidateIds.has(m.user_id) && !selectedForGrant.has(m.user_id));
    const isLast = ownerStep === ownerTargets.length - 1;
    const goBack = () => {
      if (ownerStep > 0) {
        moveToOwnerStep(ownerStep - 1);
        return;
      }
      setSearch("");
      setScreen("grant");
    };
    return (
      <ModalFrame onBackdropClick={goBack} fixedHeight labelledBy="role-member-title">
        <div className={headerClass}>
          <div className="min-w-0">
            <h2 id="role-member-title" className={modalTitle}>
              サブアカウントの持ち主を選択{ownerTargets.length > 1 && `（${ownerStep + 1}/${ownerTargets.length}）`}
            </h2>
            <p className={modalSubtitle}>member か OB/OG の人から選びます。サブアカウントは 1 人 1 つまでです</p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2.5 border-b border-slate-200 bg-slate-50 px-6 py-3">
          <span className="shrink-0 text-xs text-slate-600">サブアカウント</span>
          <MemberAvatar member={ownerTarget} />
          <span className={memberNameClass}>{ownerTarget.display_name || ownerTarget.username}</span>
          <span className="shrink-0 text-xs text-slate-600">@{ownerTarget.username}</span>
        </div>
        <div className={searchWrapClass}>
          <input
            className={textInput}
            aria-label="持ち主を名前で検索"
            placeholder="名前で検索..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div key={ownerTarget.user_id} className={memberListClass} role="radiogroup" aria-labelledby="role-member-title">
          {candidates.length === 0 && (
            <p className={emptyClass}>該当するメンバーが見つかりません</p>
          )}
          {candidates.map((m) => (
            <label key={m.user_id} className={memberRowClass}>
              <input
                type="radio"
                name={`sub-account-owner-${ownerTarget.user_id}`}
                className={checkboxClass}
                checked={draftOwners[ownerTarget.user_id] === m.user_id}
                onChange={() => setDraftOwners((prev) => ({ ...prev, [ownerTarget.user_id]: m.user_id }))}
              />
              <MemberAvatar member={m} />
              <span className={memberNameClass}>{m.display_name || m.username}</span>
              <span className="shrink-0 text-xs text-slate-600">@{m.username}</span>
            </label>
          ))}
        </div>
        <div className={footerClass}>
          <button type="button" className={btnSecondary} onClick={goBack}>
            戻る
          </button>
          <button
            type="button"
            className={btnPrimary}
            onClick={() => (isLast ? confirmGrant() : moveToOwnerStep(ownerStep + 1))}
            disabled={!draftOwners[ownerTarget.user_id]}
          >
            {isLast ? `決定 (${selectedForGrant.size}名)` : "次へ"}
          </button>
        </div>
      </ModalFrame>
    );
  }

  // ── Screen: 削除相手を選ぶ ──
  if (screen === "revoke") {
    const filteredCurrent = currentMembers.filter((m) => {
      const q = search.toLowerCase();
      return (
        (m.display_name ?? m.username).toLowerCase().includes(q) ||
        m.username.toLowerCase().includes(q)
      );
    });
    return (
      <ModalFrame onBackdropClick={() => setScreen("list")} fixedHeight labelledBy="role-member-title">
        <div className={headerClass}>
          <h2 id="role-member-title" className={modalTitle}>ロールを削除するメンバーを選択</h2>
          <button type="button" className={modalCloseBtn} onClick={() => setScreen("list")} aria-label="閉じる">
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>
        <div className={searchWrapClass}>
          <input
            className={textInput}
            aria-label="名前で検索"
            placeholder="名前で検索..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className={memberListClass}>
          {filteredCurrent.length === 0 && (
            <p className={emptyClass}>
              {currentMembers.length === 0 ? "このロールを持つメンバーはいません" : "該当するメンバーが見つかりません"}
            </p>
          )}
          {filteredCurrent.map((m) => {
            const checked = selectedForRevoke.has(m.user_id);
            return (
              <label key={m.user_id} className={memberRowClass}>
                <input
                  type="checkbox"
                  className={checkboxClass}
                  checked={checked}
                  onChange={() => {
                    setSelectedForRevoke((prev) => {
                      const next = new Set(prev);
                      if (next.has(m.user_id)) next.delete(m.user_id);
                      else next.add(m.user_id);
                      return next;
                    });
                  }}
                />
                <MemberAvatar member={m} />
                <span className={memberNameClass}>{m.display_name || m.username}</span>
                {!m.username && <span className="shrink-0 font-mono text-xs text-slate-600">{m.user_id}</span>}
              </label>
            );
          })}
        </div>
        <div className={footerClass}>
          <button type="button" className={btnSecondary} onClick={() => setScreen("list")}>
            戻る
          </button>
          <button
            type="button"
            className={btnDanger}
            onClick={confirmRevoke}
            disabled={selectedForRevoke.size === 0}
          >
            削除 ({selectedForRevoke.size}名)
          </button>
        </div>
      </ModalFrame>
    );
  }

  // ── Screen: メンバー一覧（デフォルト） ──
  const displayName = (m: Member) => m.display_name || m.username;
  // 保存前の持ち主だけを示す（保存済みの対応は、この画面では読み込んでいない）
  const ownerLabel = (userId: string): string | null => {
    if (!ownerSelection || savedMemberIds.has(userId)) return null;
    const ownerId = owners[userId] ?? ownerSelection.selected[userId];
    const owner = allMembers.find((m) => m.user_id === ownerId);
    return owner ? `持ち主: ${displayName(owner)}` : null;
  };
  return (
    <ModalFrame onBackdropClick={onClose} fixedHeight labelledBy="role-member-title">
      <div className={headerClass}>
        <div>
          <h2 id="role-member-title" className={modalTitle}>{roleName}</h2>
          <p className={modalSubtitle}>このロールを持つメンバー ({currentMembers.length}名)</p>
        </div>
      </div>

      <div className={memberListClass}>
        {currentMembers.length === 0 && (
          <p className={emptyClass}>メンバーがいません</p>
        )}
        {currentMembers.map((m) => (
          <div key={m.user_id} className={memberRowBaseClass}>
            <MemberAvatar member={m} />
            <span className={memberNameClass}>{displayName(m)}</span>
            {ownerLabel(m.user_id) && <span className={tagNeutral}>{ownerLabel(m.user_id)}</span>}
            <span className="shrink-0 text-xs text-slate-600">{m.username ? `@${m.username}` : m.user_id}</span>
          </div>
        ))}
      </div>

      <div className={footerClass}>
        {!readOnly && !isLocked && (
          <div className="flex gap-2">
            <button
              type="button"
              className={btnDanger}
              onClick={() => { setSearch(""); setSelectedForRevoke(new Set()); setScreen("revoke"); }}
              disabled={localMemberIds.size === 0}
            >
              削除
            </button>
            <button
              type="button"
              className={btnPrimary}
              onClick={() => { setSearch(""); setSelectedForGrant(new Set()); setScreen("grant"); }}
            >
              付与
            </button>
          </div>
        )}
        {isLocked && (
          <span className={lockedMsgClass}><Lock className="size-3.5 shrink-0" aria-hidden="true" />Bot が操作できないロールは編集できません</span>
        )}
        {readOnly && !isLocked && (
          <span className={lockedMsgClass}><Lock className="size-3.5 shrink-0" aria-hidden="true" />閲覧のみ（付与・削除は各カテゴリから行えます）</span>
        )}
        <div className="flex gap-2">
          <button type="button" className={btnSecondary} onClick={onClose}>
            戻る
          </button>
          {!readOnly && (
            <button
              type="button"
              className={btnPrimary}
              onClick={handleCommit}
              disabled={!hasChanges}
            >
              変更を確定
            </button>
          )}
        </div>
      </div>
    </ModalFrame>
  );
}
