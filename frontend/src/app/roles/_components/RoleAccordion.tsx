// 役割: カテゴリアコーディオン（権限エディターパネル統合）

"use client";

import { useEffect, useId, useMemo, useState, useRef, useCallback } from "react";
import { ChevronRight, FolderPlus, Plus, Search } from "lucide-react";
import { DndContext } from "@dnd-kit/core";
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { useCategoryDnd } from "./useCategoryDnd";
import RoleList from "./RoleList";
import MembersPanel from "./MembersPanel";
import { rebaseAssignments, replaceSyncedAssignments } from "./memberSync";
import PermissionEditorPanel from "./PermissionEditor";
import NewRoleModal from "./NewRoleModal";
import RoleMemberModal from "./RoleMemberModal";
import EditCategoryModal from "./EditCategoryModal";
import SortableCategoryItem from "./SortableCategoryItem";
import RoleDiffModal from "./RoleDiffModal";
import { useRoleModals } from "./useRoleModals";
import { calculateDifferences, buildManifestPatchPayload } from "./roleDiff";
import { moveToCategory, nextDisplayOrder, positionAtBottom, reorderInCategory, sortRoles } from "./roleOrder";
import { ownerCandidates, type SubAccountOwners } from "./subAccountOwners";
import { pushErrorMessage, readSaveErrorCause, saveErrorMessage } from "./saveError";
import {
  fetchRoleMembers,
  patchManifest,
  pushRolesToDiscord,
} from "@/lib/api/roles";
import {
  btnPrimary, btnSecondary, chevron, groupCard, groupCount, groupHeader, groupName, textInput, unsavedBar, unsavedBarBtn,
} from "./roleStyles";
import StatusBanner, { BOT_CONTROL_UNKNOWN_MESSAGE, type Status } from "./StatusBanner";
import { choiceClass, inputClass } from "@/components/forms/FormField";
import { isAdmin } from "@/lib/permissions";
import type { MemberListResponse } from "@/actions/members";
import type { Category, Role, Member } from "@/types/roles";

/** Discord 送信（push）の結果件数。送信後のリロードでクエリパラメータから復元する */
export type PushResult = {
  updated: number;
  created: number;
  deleted: number;
  reordered: number;
  skippedMembers: number;
};

type Props = {
  categories: Category[];
  roles: Role[];
  /** Bot の実効権限。null なら、Bot の操作可能範囲を特定できていない（#213） */
  botPermissions: number | null;
  /** 閲覧者のアプリロール。admin 以外では何も表示しない */
  accessRole: string;
  pushResult?: PushResult | null;
};

type AdminRoleAccordionProps = Omit<Props, "accessRole">;

/** push 結果を利用者向けの文言にする。0 件の項目は省く */
function formatPushResultMessage({ updated, created, deleted, reordered, skippedMembers }: PushResult): string {
  const counts: [string, number][] = [
    ["更新", updated],
    ["作成", created],
    ["削除", deleted],
    ["並び替え", reordered],
  ];
  const details = counts.filter(([, n]) => n > 0).map(([label, n]) => `${label} ${n} 件`);
  const summary = details.length > 0 ? `Discord に反映しました（${details.join("・")}）` : "Discord に反映しました";
  if (skippedMembers > 0) {
    return `${summary}。ギルド外のメンバー ${skippedMembers} 人分の割り当てはDBに保持し、反映をスキップしました`;
  }
  return summary;
}

function pushResultStatus(pushResult: PushResult): Status {
  return {
    kind: pushResult.skippedMembers > 0 ? "info" : "success",
    msg: formatPushResultMessage(pushResult),
  };
}

const withPermissions = (categories: Category[]): Category[] =>
  categories.map((c) => ({ ...c, permissions: c.permissions ?? 0 }));

/** 「未分類」の開閉の状態に使う ID（カテゴリの ID と重ならない値） */
const UNCATEGORIZED_ID = "__uncategorized__";

/** エラー以外の操作結果を表示しておく時間 */
const STATUS_DURATION_MS = 5000;

// ===== Component =====

/**
 * admin 向けのロール管理画面。
 * /roles では admin のみ RoleAccordion を表示し、member / sub_user / obog は MemberSelfView を表示する（roles/page.tsx）。
 * 呼び出し側の振り分けに頼らず、admin 以外には何も表示しない。
 */
export default function RoleAccordion({ accessRole, ...props }: Props) {
  if (!isAdmin(accessRole)) return null;
  return <AdminRoleAccordion {...props} />;
}

function AdminRoleAccordion({ categories: initCategories, roles: initRoles, botPermissions: botPermissionsValue, pushResult = null }: AdminRoleAccordionProps) {
  const [query, setQuery] = useState("");
  const [allRoles, setAllRoles] = useState<Role[]>(initRoles);
  const [localCategories, setLocalCategories] = useState<Category[]>(() => withPermissions(initCategories));
  const [collapsedIds, setCollapsedIds] = useState<Set<string>>(new Set());
  const [hasUnsaved, setHasUnsaved] = useState(false);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");

  // Selection (category creation mode)
  const [selectedRoleIds, setSelectedRoleIds] = useState<Set<string>>(new Set());
  const [isSelectMode, setIsSelectMode] = useState(false);
  const [newCategoryName, setNewCategoryName] = useState("");
  const [newCategoryRestricted, setNewCategoryRestricted] = useState(false);

  // Status banner（Discord 送信後のリロードで渡された結果があれば、最初に表示する）
  const [status, setStatus] = useState<Status | null>(() => (pushResult ? pushResultStatus(pushResult) : null));
  const statusTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // ===== Modals state (via useRoleModals) =====
  const {
    permTarget,
    setPermTarget,
    openCategoryPermissions,
    openRolePermissions,
    showNewRole,
    setShowNewRole,
    editingRole,
    setEditingRole,
    openEditRoleModal,
    editingCategory,
    setEditingCategory,
    memberModalRole,
    setMemberModalRole,
    memberModalReadOnly,
    openMemberModal,
    openMemberModalReadOnly,
    showDiffModal,
    setShowDiffModal,
    diffData,
    setDiffData,
  } = useRoleModals(localCategories);

  // ===== Member management =====
  const [allMembers, setAllMembers] = useState<Member[]>([]);
  const [membersByRole, setMembersByRole] = useState<Record<string, string[]>>({});
  const initialAssignmentsRef = useRef<Record<string, string[]>>({});
  const [baseMembersByRole, setBaseMembersByRole] = useState<Record<string, string[]>>({});
  // sub垢 を付ける人ごとに選んだ持ち主（保存するまで手元に持つ。#364）
  const [subAccountOwners, setSubAccountOwners] = useState<SubAccountOwners>({});

  // ===== Diff pending state =====
  const [pendingRoles, setPendingRoles] = useState<Role[] | null>(null);
  const [pendingCats, setPendingCats] = useState<Category[] | null>(null);
  
  // Store initial values for diff calculation
  const [baseRoles, setBaseRoles] = useState<Role[]>(initRoles);
  const [baseCategories, setBaseCategories] = useState<Category[]>(initCategories);

  // エラーは、原因や対処法を読み切れるよう自動では消さない（閉じるボタンか、次の表示で消える。#271）
  const showStatus = useCallback((s: Status, durationMs = s.kind === "error" ? 0 : STATUS_DURATION_MS) => {
    setStatus(s);
    if (statusTimerRef.current) clearTimeout(statusTimerRef.current);
    if (durationMs > 0) {
      statusTimerRef.current = setTimeout(() => setStatus(null), durationMs);
    }
  }, []);

  // Discord 送信の結果を一定時間で消し、再読み込みで再表示されないよう URL からクエリパラメータを消す
  useEffect(() => {
    if (!pushResult) return;
    if (statusTimerRef.current) clearTimeout(statusTimerRef.current);
    statusTimerRef.current = setTimeout(() => setStatus(null), STATUS_DURATION_MS);
    window.history.replaceState(null, "", "/roles");
  }, [pushResult]);

  // 一覧を読み直したとき（router.refresh）は、手元の変更を捨てて新しい内容に合わせる。
  // 古い内容を一度描画しないよう、effect ではなく描画中に更新する
  const [appliedProps, setAppliedProps] = useState({ initRoles, initCategories });
  if (appliedProps.initRoles !== initRoles || appliedProps.initCategories !== initCategories) {
    setAppliedProps({ initRoles, initCategories });
    setAllRoles(initRoles);
    setLocalCategories(withPermissions(initCategories));
    setBaseRoles(initRoles);
    setBaseCategories(initCategories);
    setHasUnsaved(false);
    setSaveState("idle");
    setSelectedRoleIds(new Set());
    setIsSelectMode(false);
    setNewCategoryName("");
    setPermTarget(null);
  }

  useEffect(() => {
    fetchRoleMembers()
      .then((data) => {
        if (data.members) setAllMembers(data.members);
        if (data.assignments) {
          setMembersByRole(data.assignments);
          setBaseMembersByRole(JSON.parse(JSON.stringify(data.assignments))); // Deep copy for diff calculation
          initialAssignmentsRef.current = JSON.parse(JSON.stringify(data.assignments)); // Deep copy for payload creation
        }
      })
      .catch((e) => console.error("Failed to fetch members", e));
  }, []);

  // メンバーの名前・アイコンと付与候補を取り直す。割当は、同期で Discord に合わせたロール（Bot が操作できないロール）だけを
  // 置き換える（#239）。すべて置き換えると、保存していない割当の変更が消える
  const refreshAfterSync = useCallback(async (synced: MemberListResponse) => {
    try {
      const data = await fetchRoleMembers();
      if (data.members) setAllMembers(data.members);
      const fetched = data.assignments;
      const syncedRoleIds = synced.assignment_sync?.role_ids ?? [];
      if (!fetched || syncedRoleIds.length === 0) return;
      setMembersByRole((prev) => replaceSyncedAssignments(prev, fetched, syncedRoleIds));
      setBaseMembersByRole((prev) => replaceSyncedAssignments(prev, fetched, syncedRoleIds));
      initialAssignmentsRef.current = replaceSyncedAssignments(initialAssignmentsRef.current, fetched, syncedRoleIds);
    } catch (e) {
      console.error("Failed to refresh members after sync", e);
    }
  }, []);

  // 保存の後に割当を取り直す。Backend が一緒に外した割当（OB/OG にした人の学年ロールなど。#352）が画面に残ると、
  // 次の保存で差分に入らず、DB と食い違う
  const refreshAfterSave = useCallback(async (saved: Record<string, string[]>) => {
    try {
      const { assignments: fetched } = await fetchRoleMembers();
      if (!fetched) return;
      setMembersByRole((prev) => rebaseAssignments(prev, saved, fetched));
      setBaseMembersByRole(fetched);
      initialAssignmentsRef.current = fetched;
    } catch (e) {
      console.error("Failed to refresh assignments after save", e);
    }
  }, []);

  const normalizedQuery = query.trim().toLowerCase();
  const filteredRoles = useMemo(() => {
    const sorted = sortRoles(allRoles, localCategories);
    if (!normalizedQuery) return sorted;
    return sorted.filter((r) => r.name.toLowerCase().includes(normalizedQuery));
  }, [allRoles, localCategories, normalizedQuery]);
  const uncategorizedRoles = filteredRoles.filter((r) => r.category_id === null);

  // Category DnD
  // サーバーとブラウザで同じ ID になるよう、dnd-kit の連番ではなく useId の値を渡す
  const categoryDndId = useId();
  const {
    sensors: useCatDndSensors,
    collisionDetection: catCollisionDetection,
    handleDragEnd: handleCategoryDragEnd,
  } = useCategoryDnd({
    categories: localCategories,
    setCategories: setLocalCategories,
    onReorder: () => {
      setHasUnsaved(true);
      setSaveState("idle");
    },
  });

  // ===== Persist (with diff confirmation) =====
  async function persistRoles(nextRoles: Role[], nextCats: Category[]) {
    // Calculate differences
    const diff = calculateDifferences(
      nextRoles,
      baseRoles,
      nextCats,
      baseCategories,
      membersByRole,
      baseMembersByRole
    );
    setDiffData(diff);
    setPendingRoles(nextRoles);
    setPendingCats(nextCats);
    setShowDiffModal(true);
  }

  // ===== Execute save + Discord push (called after diff confirmation) =====
  async function executeSave() {
    if (!pendingRoles || !pendingCats) return;
    
    setShowDiffModal(false);
    setSaveState("saving");
    try {
      // 1. Calculate Diff & Build Payload
      const { payload, hasDiff } = buildManifestPatchPayload(
        pendingRoles,
        baseRoles,
        pendingCats,
        baseCategories,
        membersByRole,
        initialAssignmentsRef.current,
        subAccountOwners
      );

      // 差分が全く無い場合は早期リターン
      if (!hasDiff) {
        setHasUnsaved(false);
        setSaveState("idle");
        showStatus({ kind: "info", msg: "変更点はありませんでした" });
        setPendingRoles(null);
        setPendingCats(null);
        return;
      }

      // 2. DB保存（PATCH /api/manifest）
      showStatus({ kind: "info", msg: "DBに保存中..." });
      const res = await patchManifest(payload);

      if (!res.ok) {
        setSaveState("error");
        // Backend の文言は表示せず、detail.code で固定文言を出し分ける（docs/logging-and-errors.md §3.3）。
        // 原因のメンバー・ロールは、ID から画面の一覧で名前を引いて示す（#263）
        const cause = await readSaveErrorCause(res);
        showStatus({ kind: "error", msg: saveErrorMessage(cause, pendingRoles, allMembers) });
        setPendingRoles(null);
        setPendingCats(null);
        return;
      }

      // 3. 保存成功: ベースラインをリセット（重複保存防止）
      setBaseRoles(pendingRoles);
      setBaseCategories(pendingCats);
      initialAssignmentsRef.current = JSON.parse(JSON.stringify(membersByRole));
      setSubAccountOwners({});
      setHasUnsaved(false);
      setSaveState("saved");
      setPendingRoles(null);
      setPendingCats(null);
      await refreshAfterSave(membersByRole);

      // 4. Discord同期（POST /api/roles/push）
      showStatus({ kind: "info", msg: "Discordへ同期中..." });
      const pushBody = await pushRolesToDiscord();

      if (!pushBody.ok) {
        showStatus({ kind: "error", msg: pushErrorMessage(pushBody) });
        return;
      }

      // 5. 全て成功 → ページリロード
      window.location.href = `/roles?pushed=1&updated=${pushBody.updated ?? 0}&created=${pushBody.created ?? 0}&deleted=${pushBody.deleted ?? 0}&reordered=${pushBody.reordered ?? 0}&skipped_members=${pushBody.skipped_members ?? 0}&t=${Date.now()}`;
    } catch {
      setSaveState("error");
      showStatus({ kind: "error", msg: "保存に失敗しました。接続を確認してください。" });
      setPendingRoles(null);
      setPendingCats(null);
    }
  }

  // ===== Reorder =====
  function reorderGroup(orderedRoleIds: string[]) {
    const nextRoles = reorderInCategory(allRoles, localCategories, orderedRoleIds);
    if (!nextRoles) return;
    setAllRoles(nextRoles);
    setHasUnsaved(true);
    setSaveState("idle");
  }

  // ===== Accordion =====
  function toggleCollapse(id: string) {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  // ===== Selection / Category creation =====
  function toggleSelectMode() {
    setIsSelectMode((v) => !v);
    setSelectedRoleIds(new Set());
    setNewCategoryName("");
    setNewCategoryRestricted(false);
  }

  function toggleSelectRole(id: string) {
    setSelectedRoleIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function createCategory() {
    const name = newCategoryName.trim();
    if (!name) return;
    const newCatId = `cat_${Date.now()}`;
    const newCat: Category = {
      id: newCatId,
      name,
      display_order: nextDisplayOrder(localCategories),
      is_collapsed: false,
      permissions: 0,
      is_restricted: newCategoryRestricted,
    };
    setLocalCategories([...localCategories, newCat]);
    setAllRoles(moveToCategory(allRoles, localCategories, selectedRoleIds, newCatId));
    setSelectedRoleIds(new Set());
    setIsSelectMode(false);
    setNewCategoryName("");
    setNewCategoryRestricted(false);
    setHasUnsaved(true);
    setSaveState("idle");
    const restrictedLabel = newCategoryRestricted ? "（管理者専用）" : "";
    showStatus({ kind: "info", msg: `カテゴリ「${name}」${restrictedLabel}を作成しました。「変更を確定」で保存してDiscordに同期します` });
  }

  function handleEditCategorySaved(catId: string, newName: string, newIsRestricted: boolean) {
    setLocalCategories((prev) =>
      prev.map((c) =>
        c.id === catId
          ? { ...c, name: newName, is_restricted: newIsRestricted }
          : c
      )
    );
    setEditingCategory(null);
    setHasUnsaved(true);
    setSaveState("idle");
    showStatus({ kind: "info", msg: `カテゴリ「${newName}」を更新しました。「変更を確定」で保存してDiscordに同期します` });
  }

  function deleteCategory(catId: string) {
    // 削除確認ダイアログ
    const category = localCategories.find(c => c.id === catId);
    if (!confirm(`カテゴリ「${category?.name}」を削除してもよろしいですか？\n中のロールは「未分類」に移り、Discord のロール一覧の最下部に下がります。`)) {
      return;
    }
    
    const nextCats = localCategories.filter((c) => c.id !== catId);
    setLocalCategories(nextCats);
    // Uncategorize roles (don't delete them)
    const roleIds = new Set(allRoles.filter((r) => r.category_id === catId).map((r) => r.role_id));
    setAllRoles(moveToCategory(allRoles, localCategories, roleIds, null));
    setHasUnsaved(true);
    setSaveState("idle");
    showStatus({ kind: "info", msg: "カテゴリを削除しました。属していたロールは「未分類」に移動しました。「変更を確定」で保存してDiscordに同期します" });
  }

  function deleteRole(roleId: string) {
    // 削除確認ダイアログ
    const role = allRoles.find(r => r.role_id === roleId);
    if (!confirm(`ロール「${role?.name}」を削除してもよろしいですか？`)) {
      return;
    }

    setAllRoles((prev) => prev.filter((r) => r.role_id !== roleId));
    setHasUnsaved(true);
    setSaveState("idle");
    showStatus({ kind: "info", msg: "ロールを削除しました。「変更を確定」で保存してDiscordに同期します" });
  }



  function handlePermissionSave(newPermissions: number) {
    if (!permTarget) return;
    if (permTarget.kind === "category") {
      // 1. Update the category's permissions
      setLocalCategories((prev) =>
        prev.map((c) => c.id === permTarget.id ? { ...c, permissions: newPermissions } : c)
      );
      // 2. AUTO-SYNC: propagate to all roles in this category
      setAllRoles((prev) =>
        prev.map((r) => r.category_id === permTarget.id ? { ...r, permissions: newPermissions } : r)
      );
      showStatus({ kind: "info", msg: `カテゴリ「${permTarget.name}」の権限をカテゴリ内ロールに適用しました。「変更を確定」で保存してDiscordに同期します` });
    } else {
      setAllRoles((prev) =>
        prev.map((r) => r.role_id === permTarget.id ? { ...r, permissions: newPermissions } : r)
      );
      showStatus({ kind: "info", msg: `ロール「${permTarget.name}」の権限を更新しました。「変更を確定」で保存してDiscordに同期します` });
    }
    setHasUnsaved(true);
    setSaveState("idle");
    setPermTarget(null);
  }

  // ===== New Role creation / edit callback =====
  function handleRoleSaved(role: {
    role_id: string; name: string; color: string;
    hoist: boolean; mentionable: boolean; permissions: number;
    position: number; category_id: string | null; is_our_bot?: boolean;
  }) {
    if (editingRole) {
      // 編集モード: 既存ロールを更新
      // カテゴリを変えたら、移動先の末尾に入れる（並び順は、モーダルの値ではなく手元の値を使う）
      const moved = moveToCategory(allRoles, localCategories, new Set([role.role_id]), role.category_id);
      setAllRoles(moved.map((r) => r.role_id === role.role_id ? { ...r, ...role, position: r.position } : r));
      setEditingRole(null);
      setShowNewRole(false);
      showStatus({ kind: "success", msg: `ロール「${role.name}」を更新しました。「変更を確定」で保存してDiscordに同期します` });
    } else {
      // 新規作成モード
      setAllRoles([
        ...allRoles,
        { ...role, position: positionAtBottom(allRoles, role.category_id), bot_manageable: true, bot_movable: true, is_locked: false },
      ]);
      setShowNewRole(false);
      showStatus({ kind: "success", msg: `ロール「${role.name}」を追加しました。「変更を確定」で保存してDiscordに同期します` });
    }
    setHasUnsaved(true);
    setSaveState("idle");
  }


  function handleMemberCommit(roleId: string, add: string[], remove: string[], owners: SubAccountOwners) {
    setSubAccountOwners((prev) => ({ ...prev, ...owners }));
    setMembersByRole((prev) => {
      const current = new Set(prev[roleId] ?? []);
      add.forEach((id) => current.add(id));
      remove.forEach((id) => current.delete(id));
      return { ...prev, [roleId]: [...current] };
    });
    setMemberModalRole(null);
    setHasUnsaved(true);
    setSaveState("idle");
    const detail = `付与 ${add.length}名 / 削除 ${remove.length}名`;
    showStatus({ kind: "success", msg: `メンバー割り当てを変更しました（${detail}）。「変更を確定」で保存してDiscordに同期します` });
  }


  // Bot の操作可能範囲は Backend が判定する。特定できないときは、push と同じくすべて操作不可にする（#213）
  const botControlUnknown = botPermissionsValue === null;
  const botPermissions = BigInt(botPermissionsValue ?? 0);

  return (
    <div className="flex w-full flex-col gap-5">
      {/* Page header */}
      <div className="mb-2 flex flex-col gap-2.5">
        <h1 className="text-3xl leading-snug font-bold">ロール管理</h1>
        <p className="text-body text-slate-700">Discord サーバーのロールとカテゴリ、権限を管理できます。</p>
      </div>

      {/* Status banner */}
      {/* key: 種別が変わったら要素を作り直し、role="alert" を読み上げ環境に新しい通知として伝える */}
      {status && <StatusBanner key={status.kind} status={status} onClose={() => setStatus(null)} />}

      {botControlUnknown && <StatusBanner status={{ kind: "error", msg: BOT_CONTROL_UNKNOWN_MESSAGE }} />}

      {/* Top action bar */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-45 flex-1">
          <Search className="pointer-events-none absolute top-3.5 left-3 size-4 text-slate-500" aria-hidden="true" />
          <input
            type="search"
            className={`${textInput} pl-9`}
            aria-label="ロールを検索"
            placeholder="ロールを検索..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        {/* PushButton は executeSave() 内で自動呼出しされるため非表示 */}
        <button type="button" className={btnPrimary} onClick={() => setShowNewRole(true)} disabled={botControlUnknown}>
          <Plus className="size-4" aria-hidden="true" />
          ロール作成
        </button>
        <button
          type="button"
          className={btnSecondary}
          onClick={toggleSelectMode}
          title="カテゴリ作成"
        >
          {isSelectMode ? (
            "戻る"
          ) : (
            <>
              <FolderPlus className="size-4" aria-hidden="true" />
              カテゴリ作成
            </>
          )}
        </button>
      </div>

      {/* Category creation selection bar */}
      {isSelectMode && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-300 bg-white px-4 py-3 text-sm font-medium">
          <span className="min-w-30 flex-1">
            チェックしたロールをカテゴリに追加します（選択数: {selectedRoleIds.size}）
          </span>
          <input
            type="text"
            className={`${inputClass} h-11 sm:w-60`}
            aria-label="カテゴリ名"
            placeholder="カテゴリ名を入力"
            value={newCategoryName}
            onChange={(e) => setNewCategoryName(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") createCategory(); }}
          />
          <label className="flex min-h-11 cursor-pointer items-center gap-2 whitespace-nowrap text-sm">
            <input
              type="checkbox"
              className={choiceClass}
              checked={newCategoryRestricted}
              onChange={(e) => setNewCategoryRestricted(e.target.checked)}
            />
            管理者専用
          </label>
          <button type="button" className={btnPrimary} onClick={createCategory}
            disabled={!newCategoryName.trim()}>
            作成
          </button>
        </div>
      )}

      {/* Role board */}
      <div className="flex flex-col gap-3">

        {/* ===== Categorized groups with DnD reordering ===== */}
        <DndContext
          id={categoryDndId}
          sensors={useCatDndSensors}
          collisionDetection={catCollisionDetection}
          onDragEnd={handleCategoryDragEnd}
        >
          <SortableContext items={localCategories.map((c) => c.id)} strategy={verticalListSortingStrategy}>
            {localCategories.map((cat) => {
              const catRoles = filteredRoles.filter((r) => r.category_id === cat.id);
              const isOpen = !collapsedIds.has(cat.id);
              return (
                <SortableCategoryItem
                  key={cat.id}
                  cat={cat}
                  catRoles={catRoles}
                  isOpen={isOpen}
                  isSelectMode={isSelectMode}
                  selectedRoleIds={selectedRoleIds}
                  onToggleCollapse={toggleCollapse}
                  onOpenCategoryPermissions={openCategoryPermissions}
                  onDeleteCategory={deleteCategory}
                  onToggleSelect={toggleSelectRole}
                  onReorder={!isSelectMode ? reorderGroup : undefined}
                  onOpenRolePermissions={!isSelectMode ? openRolePermissions : undefined}
                  onDeleteRole={!isSelectMode ? deleteRole : undefined}
                  onOpenMemberModal={!isSelectMode ? openMemberModal : undefined}
                  onEditRole={!isSelectMode ? openEditRoleModal : undefined}
                  onEditCategory={!isSelectMode ? setEditingCategory : undefined}
                />
              );
            })}
          </SortableContext>
        </DndContext>

        {/* ===== 未分類のロール（並び順では最下部） ===== */}
        {uncategorizedRoles.length > 0 && (
          <div className={groupCard}>
            <div
              className={groupHeader}
              onClick={() => toggleCollapse(UNCATEGORIZED_ID)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") toggleCollapse(UNCATEGORIZED_ID); }}
            >
              <ChevronRight className={chevron(!collapsedIds.has(UNCATEGORIZED_ID))} aria-hidden="true" />
              <span className={groupName}>未分類</span>
              <span className={groupCount}>{uncategorizedRoles.length}</span>
            </div>
            {!collapsedIds.has(UNCATEGORIZED_ID) && (
              <RoleList
                roles={uncategorizedRoles}
                showHeader={false}
                selectedIds={isSelectMode ? selectedRoleIds : undefined}
                onToggleSelect={isSelectMode ? toggleSelectRole : undefined}
                onReorder={!isSelectMode ? reorderGroup : undefined}
                onPermissions={!isSelectMode ? openRolePermissions : undefined}
                onDelete={!isSelectMode ? deleteRole : undefined}
                onMembers={!isSelectMode ? openMemberModal : undefined}
                onEdit={!isSelectMode ? openEditRoleModal : undefined}
              />
            )}
          </div>
        )}

        {/* ===== 全ロールの並び順の確認（操作は各カテゴリで行う） ===== */}
        <div className={groupCard}>
          <div
            className={groupHeader}
            onClick={() => toggleCollapse("__all_roles__")}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") toggleCollapse("__all_roles__"); }}
          >
            <ChevronRight
              className={chevron(!collapsedIds.has("__all_roles__"))}
              aria-hidden="true"
            />
            <span className={groupName}>ロール一覧</span>
            <span className={groupCount}>{filteredRoles.length}</span>
          </div>
          {!collapsedIds.has("__all_roles__") && (
            <RoleList
              roles={filteredRoles}
              showHeader={false}
              onMembers={!isSelectMode ? openMemberModalReadOnly : undefined}
              membersReadOnly
            />
          )}
        </div>
      </div>

      {/* Floating save bar */}
      {hasUnsaved && (
        <div className={unsavedBar}>
          <span>未送信の変更があります</span>
          <button
            type="button"
            className={unsavedBarBtn}
            disabled={saveState === "saving"}
            onClick={() => persistRoles(allRoles, localCategories)}
          >
            {saveState === "saving" ? "処理中..." : "変更を確定"}
          </button>
        </div>
      )}

      {/* Permission editor panel */}
      {permTarget && (
        <PermissionEditorPanel
          key={`${permTarget.kind}:${permTarget.id}`}
          target={permTarget}
          botPermissions={botPermissions}
          onSave={handlePermissionSave}
          onClose={() => setPermTarget(null)}
        />
      )}

      {/* New role / edit role modal */}
      {showNewRole && (
        <NewRoleModal
          categories={localCategories}
          botPermissions={botPermissions}
          onSaved={handleRoleSaved}
          onClose={() => { setShowNewRole(false); setEditingRole(null); }}
          editingRole={editingRole}
          categoryOnly={editingRole !== null && !editingRole.bot_manageable}
        />
      )}

      {/* Edit Category Modal */}
      {editingCategory && (
        <EditCategoryModal
          category={editingCategory}
          onSaved={handleEditCategorySaved}
          onClose={() => setEditingCategory(null)}
        />
      )}

      {/* Member management modal */}
      {memberModalRole && (
        <RoleMemberModal
          roleName={memberModalRole.name}
          roleId={memberModalRole.role_id}
          allMembers={allMembers}
          currentMemberIds={membersByRole[memberModalRole.role_id] ?? []}
          ownerSelection={
            memberModalRole.membership_type === "sub_user"
              ? {
                  candidates: ownerCandidates(allRoles, membersByRole, allMembers),
                  savedMemberIds: baseMembersByRole[memberModalRole.role_id] ?? [],
                  selected: subAccountOwners,
                }
              : undefined
          }
          onCommit={(add, remove, owners) => handleMemberCommit(memberModalRole.role_id, add, remove, owners)}
          onClose={() => setMemberModalRole(null)}
          isLocked={!memberModalRole.bot_manageable}
          readOnly={memberModalReadOnly}
        />
      )}

      {/* Members management panel */}
      <MembersPanel onSynced={refreshAfterSync} />

      {/* Diff confirmation modal */}
      {showDiffModal && diffData && pendingRoles && (
        <RoleDiffModal
          diffData={diffData}
          nextRoles={pendingRoles}
          onClose={() => setShowDiffModal(false)}
          onConfirm={executeSave}
        />
      )}
    </div>
  );
}
