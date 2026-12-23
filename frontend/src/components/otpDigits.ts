// 役割: 確認コードの入力欄に届いた文字列を、各枠の値に変換する

type DigitsUpdate = {
  /** 更新後の各枠の値 */
  values: string[];
  /** 次にフォーカスする枠。移さないときは null */
  focus: number | null;
};

const onlyDigits = (text: string) => text.replace(/[^0-9]/g, "");

/**
 * まとめて届いた数字を各枠に分配する（貼り付け・OS の自動入力・キーボードの候補）。
 * 全桁分あれば先頭の枠から、足りなければ入力した枠から順に埋める。数字がなければ null
 */
export function distributeDigits(values: readonly string[], idx: number, text: string): DigitsUpdate | null {
  const length = values.length;
  const digits = onlyDigits(text).slice(0, length);
  if (!digits) return null;

  const start = digits.length >= length ? 0 : idx;
  const filled = digits.slice(0, length - start);
  const next = [...values];
  for (let i = 0; i < filled.length; i++) next[start + i] = filled[i];
  // 最後に埋めた枠の次へ（最後の枠まで埋まった場合は最後の枠へ）移す
  return { values: next, focus: Math.min(start + filled.length, length - 1) };
}

/**
 * 1 つの枠の change イベントで届いた値（枠に残っている数字を含む）を反映する。
 * caret は入力後のカーソル位置（取得できないときは null で、末尾とみなす）
 */
export function applyInput(values: readonly string[], idx: number, text: string, caret: number | null): DigitsUpdate {
  let digits = onlyDigits(text);

  // 埋まっている枠に入力すると、元の数字も一緒に届く。それを除いて、新しく入力した分だけを使う。
  // ちょうど全桁分のときは、自動入力で枠の値ごと置き換わったコードとみなし、そのまま使う
  const current = values[idx];
  if (current && digits.length > 1 && digits.length !== values.length) {
    // カーソルは入力した文字の直後にあるため、その後ろに数字があれば、それが元の数字。
    // 値の比較だけで決めると、コードの先頭が元の数字と同じときにコードの側を削ってしまう
    const currentIsLast = caret !== null && onlyDigits(text.slice(caret)) === current;
    if (currentIsLast) digits = digits.slice(0, -1);
    else if (digits.startsWith(current)) digits = digits.slice(1);
  }

  return distributeDigits(values, idx, digits) ?? { values: values.map((v, i) => (i === idx ? "" : v)), focus: null };
}
