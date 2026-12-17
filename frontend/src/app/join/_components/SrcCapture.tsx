"use client";

// 役割: ページを開いたときの ?s=（流入元）を sessionStorage に保存する（画面には何も表示しない）

import { useEffect } from "react";
import { captureSrc } from "./joinSource";

export default function SrcCapture() {
  useEffect(() => {
    try {
      captureSrc(window.location.search, window.sessionStorage);
    } catch {
      // sessionStorage が使えない環境（プライベートモードの制限など）では計測しない
    }
  }, []);
  return null;
}
