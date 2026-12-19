"use client";

import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import RoleList from "./RoleList";
import { btnCompact, btnIconDanger, chevron, dragHandle, groupCard, groupCount, groupHeader, groupName } from "./roleStyles";
import type { Category, Role } from "@/types/roles";

import { ChevronRight, GripVertical, Shield, X } from "lucide-react";

// ===== SortableCategoryItem Props =====

export type SortableCategoryItemProps = {
  cat: Category;
  catRoles: Role[];
  isOpen: boolean;
  isSelectMode: boolean;
  selectedRoleIds: Set<string>;
  botPosition: number | undefined;
  onToggleCollapse: (id: string) => void;
  onOpenCategoryPermissions: (cat: Category) => void;
  onDeleteCategory: (id: string) => void;
  onToggleSelect: (id: string) => void;
  onReorder: ((ids: string[]) => void) | undefined;
  onOpenRolePermissions: ((role: Role) => void) | undefined;
  onDeleteRole: ((id: string) => void) | undefined;
  onOpenMemberModal: ((role: Role) => void) | undefined;
  onEditRole: ((role: Role) => void) | undefined;
  onEditCategory: ((cat: Category) => void) | undefined;
};

export default function SortableCategoryItem({
  cat,
  catRoles,
  isOpen,
  isSelectMode,
  selectedRoleIds,
  botPosition,
  onToggleCollapse,
  onOpenCategoryPermissions,
  onDeleteCategory,
  onToggleSelect,
  onReorder,
  onOpenRolePermissions,
  onDeleteRole,
  onOpenMemberModal,
  onEditRole,
  onEditCategory,
}: SortableCategoryItemProps) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: cat.id });
  // dnd-kit の位置・遷移は実行時の値のため style で指定する（styling-guide.md「インラインスタイルの例外」）
  const catStyle = {
    // scaleX/scaleYを1に固定してドラッグ時の引き伸ばしを防ぐ
    transform: CSS.Transform.toString(transform ? { ...transform, scaleX: 1, scaleY: 1 } : null),
    transition,
  };

  return (
    <div ref={setNodeRef} style={catStyle} className={`${groupCard} ${isDragging ? "opacity-50" : ""}`}>
      <div
        className={groupHeader}
        onClick={() => onToggleCollapse(cat.id)}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") onToggleCollapse(cat.id);
        }}
      >
        <ChevronRight
          className={chevron(isOpen)}
          aria-hidden="true"
        />
        {/* Drag handle */}
        <span
          {...attributes}
          {...listeners}
          className={`${dragHandle} ${isDragging ? "cursor-grabbing" : "cursor-grab"}`}
          title="ドラッグでカテゴリを並び替え"
          onClick={(e) => e.stopPropagation()}
        >
          <GripVertical className="size-4" aria-hidden="true" />
        </span>
        <span className={groupName}>{cat.name}</span>
        <span className={groupCount}>{catRoles.length}</span>

        <span className="ml-auto flex items-center gap-2">
          <button
            type="button"
            className={btnCompact}
            onClick={(e) => {
              e.stopPropagation();
              if (onEditCategory) onEditCategory(cat);
            }}
            title="カテゴリ編集"
            aria-label={`${cat.name} を編集`}
          >
            編集
          </button>
          <button
            type="button"
            className={btnCompact}
            onClick={(e) => {
              e.stopPropagation();
              onOpenCategoryPermissions(cat);
            }}
            title="カテゴリ権限設定"
            aria-label={`${cat.name} の権限設定`}
          >
            <Shield className="size-3" aria-hidden="true" />
            権限
          </button>

          <button
            type="button"
            className={btnIconDanger}
            onClick={(e) => {
              e.stopPropagation();
              onDeleteCategory(cat.id);
            }}
            aria-label={`${cat.name} を削除`}
            title="カテゴリを削除"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </span>
      </div>

      {isOpen && (
        <RoleList
          roles={catRoles}
          showHeader={false}
          selectedIds={isSelectMode ? selectedRoleIds : undefined}
          onToggleSelect={isSelectMode ? onToggleSelect : undefined}
          onReorder={!isSelectMode ? onReorder : undefined}
          onPermissions={!isSelectMode ? onOpenRolePermissions : undefined}
          onDelete={!isSelectMode ? onDeleteRole : undefined}
          onMembers={!isSelectMode ? onOpenMemberModal : undefined}
          onEdit={!isSelectMode ? onEditRole : undefined}
          botPosition={botPosition}
        />
      )}
    </div>
  );
}
