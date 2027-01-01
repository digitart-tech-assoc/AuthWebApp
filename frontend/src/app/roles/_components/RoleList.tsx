// 役割: ロール一覧表示（DnD・チェックボックス・権限ボタン対応）

"use client";

import { useId } from "react";
import {
  DndContext,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";

import { GripVertical, Shield, X } from "lucide-react";
import { choiceClass } from "@/components/forms/FormField";
import type { Role } from "@/types/roles";
import { btnCompact, btnIconDanger, dragHandle, roleDot, roleDotColor } from "./roleStyles";

type RoleListProps = {
  roles: Role[];
  showHeader?: boolean;
  selectedIds?: Set<string>;
  onToggleSelect?: (roleId: string) => void;
  onReorder?: (orderedRoleIds: string[]) => void;
  onPermissions?: (role: Role) => void;
  onDelete?: (roleId: string) => void;
  onMembers?: (role: Role) => void;
  /** onMembers で開く画面が閲覧専用か。閲覧だけなら、Bot が操作できないロールでも開ける */
  membersReadOnly?: boolean;
  onEdit?: (role: Role) => void;
};

type SortableRoleRowProps = {
  role: Role;
  enableDrag: boolean;
  isSelected: boolean;
  /** 並び替えも編集もできない */
  isDisabled: boolean;
  /** 並び替えできない一覧では、ドラッグハンドルを出さない */
  showHandle: boolean;
  /** 編集・削除・割当ができる。false でも isDisabled でなければ、並び替えとカテゴリの変更はできる（連携サービス用のロール） */
  isEditable: boolean;
  onToggle?: () => void;
  onPermissions?: () => void;
  onDelete?: () => void;
  onMembers?: () => void;
  membersReadOnly: boolean;
  onEdit?: () => void;
};

function SortableRoleRow({
  role,
  enableDrag,
  isSelected,
  isDisabled,
  showHandle,
  isEditable,
  onToggle,
  onPermissions,
  onDelete,
  onMembers,
  membersReadOnly,
  onEdit,
}: SortableRoleRowProps) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
  } = useSortable({ id: role.role_id, disabled: !enableDrag });

  // dnd-kit の位置・遷移は実行時の値のため style で指定する（styling-guide.md「インラインスタイルの例外」）
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };

  const rowStateClass = isDisabled
    ? "cursor-not-allowed bg-slate-50"
    : isSelected
    ? "bg-slate-100"
    : "hover:bg-slate-50";

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={`flex min-h-11 flex-wrap items-center border-b border-slate-200 pr-3.5 pl-2.5 transition-colors duration-150 last:border-b-0 ${rowStateClass}`}
      title={
        isDisabled
          ? "Bot が操作できないロールは編集できません"
          : isEditable
          ? undefined
          : "連携サービス用のロールは、並び替えとカテゴリの変更だけできます"
      }
    >
      {/* Col 1: handle or checkbox */}
      <div className="flex w-8 shrink-0 items-center justify-center">
        {onToggle ? (
          <input
            type="checkbox"
            className={`${choiceClass} cursor-pointer disabled:cursor-not-allowed`}
            checked={isSelected}
            onChange={onToggle}
            aria-label={`${role.name} を選択`}
            disabled={isDisabled}
          />
        ) : showHandle && (
          <button
            type="button"
            className={`${dragHandle} ${isDisabled ? "cursor-not-allowed" : "cursor-grab active:cursor-grabbing"}`}
            aria-label={`${role.name} 並び替え`}
            disabled={!enableDrag || isDisabled}
            {...attributes}
            {...(isDisabled ? {} : listeners)}
          >
            <GripVertical className="size-4" aria-hidden="true" />
          </button>
        )}
      </div>

      {/* Col 2: dot + name */}
      <div className={`flex min-w-32 flex-1 items-center gap-2 py-2 ${isDisabled ? "cursor-not-allowed" : ""}`}>
        <span
          className={`${roleDot} ${isDisabled ? "opacity-30" : ""}`}
          style={{ backgroundColor: roleDotColor(role.color) }}
        />
        <span className={`truncate text-sm font-medium ${isDisabled ? "text-slate-500" : ""}`}>{role.name}</span>
      </div>

      {/* Col 3: action buttons */}
      <div className="ml-auto flex min-h-11 shrink-0 items-center justify-end gap-2">
        {onMembers && !onToggle && (membersReadOnly || isEditable) && (
          <button
            type="button"
            className={btnCompact}
            onClick={onMembers}
            aria-label={membersReadOnly ? `${role.name} のメンバー一覧` : `${role.name} のメンバー編集`}
            title={membersReadOnly ? "メンバーを見る" : "メンバーを編集"}
          >
            メンバー
          </button>
        )}
        {onEdit && !onToggle && !isDisabled && (
          <button
            type="button"
            className={btnCompact}
            onClick={onEdit}
            aria-label={isEditable ? `${role.name} を編集` : `${role.name} のカテゴリを変更`}
            title={isEditable ? "ロールを編集" : "カテゴリを変更"}
          >
            {isEditable ? "編集" : "カテゴリ"}
          </button>
        )}
        {onPermissions && !onToggle && isEditable && (
          <button
            type="button"
            className={btnCompact}
            onClick={onPermissions}
            aria-label={`${role.name} の権限設定`}
            title="権限設定"
          >
            <Shield className="size-3" aria-hidden="true" />
            権限
          </button>
        )}
        
        {onDelete && !onToggle && isEditable && (
          <button
            type="button"
            className={btnIconDanger}
            onClick={onDelete}
            aria-label={`${role.name} を削除`}
            title="ロールを削除"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );
}

export default function RoleList({
  roles,
  showHeader = true,
  selectedIds,
  onToggleSelect,
  onReorder,
  onPermissions,
  onDelete,
  onMembers,
  membersReadOnly = false,
  onEdit,
}: RoleListProps) {
  const dndId = useId(); // サーバーとブラウザで同じ ID にする（dnd-kit の連番はずれる）
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } })
  );

  if (roles.length === 0) {
    return <p className="border-t border-slate-200 px-4 py-5 text-center text-sm text-slate-600">ロールがありません</p>;
  }
  const enableDrag = typeof onReorder === "function" && !onToggleSelect;

  function handleDragEnd(event: DragEndEvent) {
    if (!onReorder || !event.over || event.active.id === event.over.id) {
      return;
    }
    const ids = roles.map((r) => r.role_id);
    const oldIndex = ids.indexOf(String(event.active.id));
    const newIndex = ids.indexOf(String(event.over.id));
    if (oldIndex < 0 || newIndex < 0) return;
    const nextIds = ids.slice();
    const [moved] = nextIds.splice(oldIndex, 1);
    nextIds.splice(newIndex, 0, moved);
    onReorder(nextIds);
  }

  return (
    <div className="border-t border-slate-200">
      {showHeader && (
        <div className="flex items-center border-b border-slate-200 py-2 pr-3.5 pl-2.5 text-xs font-bold text-slate-600">
          <span className="w-8 shrink-0" />
          <span className="flex-1">ロール名</span>
          {onPermissions && <span className="text-right">権限</span>}
        </div>
      )}
      <DndContext
        id={dndId}
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={handleDragEnd}
      >
        <SortableContext
          items={roles.map((r) => r.role_id)}
          strategy={verticalListSortingStrategy}
        >
          {roles.map((role) => {
            const isDisabled = !role.bot_movable;
            return (
              <SortableRoleRow
                key={role.role_id}
                role={role}
                enableDrag={enableDrag && !isDisabled}
                isSelected={selectedIds?.has(role.role_id) ?? false}
                isDisabled={isDisabled}
                showHandle={enableDrag}
                isEditable={role.bot_manageable}
                onToggle={
                  onToggleSelect
                    ? () => onToggleSelect(role.role_id)
                    : undefined
                }
                onPermissions={
                  onPermissions ? () => onPermissions(role) : undefined
                }
                onDelete={
                  onDelete ? () => onDelete(role.role_id) : undefined
                }
                onMembers={
                  onMembers ? () => onMembers(role) : undefined
                }
                membersReadOnly={membersReadOnly}
                onEdit={
                  onEdit ? () => onEdit(role) : undefined
                }
              />
            );
          })}
        </SortableContext>
      </DndContext>
    </div>
  );
}
