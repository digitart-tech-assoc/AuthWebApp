"use client"

// 役割: 対応していない退学・転出の届け出があることを、会員管理の画面で知らせる（#357）

import { useEffect, useState } from "react"
import Link from "next/link"
import { CircleAlert } from "lucide-react"
import { getPendingLeaves } from "@/actions/yearEnd"
import { alertCaution, textLink } from "@/components/site/siteStyles"

export default function PendingLeaves() {
  const [years, setYears] = useState<{ fiscal_year: number; count: number }[]>([])

  useEffect(() => {
    getPendingLeaves()
      .catch(() => [])
      .then(setYears)
  }, [])

  if (years.length === 0) return null

  return (
    <div role="status" className={alertCaution}>
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <div className="flex flex-col gap-1">
        <p className="font-semibold">退学・転出の届け出があります。確認して、ロール管理で会員種別を変更してください。</p>
        <ul>
          {years.map(({ fiscal_year, count }) => (
            <li key={fiscal_year}>
              <Link href={`/members/year-end?fiscal_year=${fiscal_year}`} className={textLink}>
                {fiscal_year}年度の届け出 {count} 件
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
