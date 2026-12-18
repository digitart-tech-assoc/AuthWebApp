// 役割: 流入元パラメータ（?s=）を受け取り、仮入会の申請まで引き継ぐ（#309）。申請では metadata.src として送る
// コードの形式と対応表は docs/analytics/src.md で定義する。ここでは値を固定せず、形だけをそろえる

/** URL のクエリパラメータ名。何を計測しているか分かりにくいよう、短い名前にする */
export const SRC_PARAM = "s";
export const SRC_STORAGE_KEY = "digitart:join-src";
export const SRC_MAX_LENGTH = 64;

/** 英小文字・数字・_ だけにし、最大 64 文字にする。何も残らなければ null */
export function normalizeSrc(value: string | null | undefined): string | null {
  if (!value) return null;
  const normalized = value.toLowerCase().replace(/[^a-z0-9_]/g, "").slice(0, SRC_MAX_LENGTH);
  return normalized.length > 0 ? normalized : null;
}

type SrcStorage = Pick<Storage, "getItem" | "setItem">;

/** URL の ?s= を保存する。最初に来たときの値を残すため、保存済みなら上書きしない */
export function captureSrc(search: string, storage: SrcStorage): void {
  const src = normalizeSrc(new URLSearchParams(search).get(SRC_PARAM));
  if (!src || storage.getItem(SRC_STORAGE_KEY)) return;
  storage.setItem(SRC_STORAGE_KEY, src);
}

/** 保存済みの src を返す。保存されていない、または形が崩れていれば null */
export function readSrc(storage: SrcStorage): string | null {
  return normalizeSrc(storage.getItem(SRC_STORAGE_KEY));
}

/** ブラウザの sessionStorage から src を読む。sessionStorage が使えなければ null */
export function readStoredSrc(): string | null {
  try {
    return readSrc(window.sessionStorage);
  } catch {
    return null;
  }
}
