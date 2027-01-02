"use client"

// 役割: 年度末の回答の反映・アカウントの統合と、Discord への反映し直しの確認。Discord へ送信すると失われるロールの変更があれば知らせる

import { useEffect, useState } from "react"
import { fetchManifest } from "@/actions/manifest"
import DriftNotice, { type DriftState } from "@/app/roles/_components/DriftNotice"
import ModalFrame from "@/components/site/ModalFrame"
import { btnPrimary, btnSecondary, formActions, panelTitle } from "@/components/site/siteStyles"
import { fetchPushPreview } from "@/lib/api/roles"
import type { Role } from "@/types/roles"

type Props = {
  title: string
  description: string
  confirmLabel: string
  sending: boolean
  onClose: () => void
  onConfirm: () => void
}

export default function ApplyConfirmModal({ title, description, confirmLabel, sending, onClose, onConfirm }: Props) {
  const [drift, setDrift] = useState<DriftState>("loading")
  // Discord へ送信する、保存済みのロール
  const [roles, setRoles] = useState<Role[]>([])

  useEffect(() => {
    let ignore = false
    Promise.all([fetchPushPreview(), fetchManifest()])
      .then(([preview, manifest]) => {
        if (ignore) return
        setRoles(manifest.roles)
        setDrift(preview)
      })
      .catch(() => {
        if (!ignore) setDrift("error")
      })
    return () => {
      ignore = true
    }
  }, [])

  return (
    <ModalFrame labelledBy="apply-confirm-title">
      <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
        <h2 id="apply-confirm-title" className={panelTitle}>
          {title}
        </h2>
        <p className="text-sm leading-relaxed text-slate-700">{description}</p>
        <DriftNotice
          drift={drift}
          nextRoles={roles}
          guide="反映すると、次の変更は失われます。残したい場合はキャンセルし、先にロール管理で同じ内容に編集して保存してください。"
          failedGuide="このまま反映すると、Discord で直接行われた変更が失われることがあります。"
        />
        <div className={formActions}>
          <button type="button" onClick={onClose} disabled={sending} className={btnSecondary}>
            キャンセル
          </button>
          <button type="button" onClick={onConfirm} disabled={sending || drift === "loading"} className={btnPrimary}>
            {sending ? "処理中..." : confirmLabel}
          </button>
        </div>
      </div>
    </ModalFrame>
  )
}
