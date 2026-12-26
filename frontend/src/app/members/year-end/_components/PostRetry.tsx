"use client"

// 役割: 始めた確認の、Discord への投稿のやり直し

import { useState } from "react"
import { CircleAlert } from "lucide-react"
import { postYearEndToDiscord } from "@/actions/yearEnd"
import { alertError, btnSecondary } from "@/components/site/siteStyles"
import { postErrorMessage } from "./yearEndList"

export default function PostRetry({ onPosted }: { onPosted: () => void }) {
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const post = async () => {
    setSending(true)
    setError(null)
    const result = await postYearEndToDiscord()
    setSending(false)
    if (result.ok) onPosted()
    else setError(postErrorMessage(result.code))
  }

  return (
    <div className="flex flex-col items-start gap-3">
      <div role="alert" className={`${alertError} w-full`}>
        <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        {error ?? "Discord への投稿が終わっていません。まだ投稿していないものを投稿してください。"}
      </div>
      <button type="button" onClick={post} disabled={sending} className={btnSecondary}>
        {sending ? "投稿中..." : "Discord に投稿する"}
      </button>
    </div>
  )
}
