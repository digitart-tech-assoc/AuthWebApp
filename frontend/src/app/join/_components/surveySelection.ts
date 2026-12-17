// 役割: アンケートの設問で、選択肢を選んだ・外したときの選択状態を決める（SurveyQuestion から使う）

/**
 * 設問の選び方。
 * - single: 1 つだけ選ぶ（ラジオボタン）。選んだものを外すことはできない
 * - multiple: いくつでも選べる（チェックボックス）。max で上限を、exclusive で他と同時に選べない選択肢を指定できる
 */
export type SelectionRule =
  | { mode: "single" }
  | { mode: "multiple"; max?: number; exclusive?: readonly string[] };

function isExclusive(rule: SelectionRule, option: string): boolean {
  return rule.mode === "multiple" && (rule.exclusive?.includes(option) ?? false);
}

/** 上限に達していて、まだ選んでいない選択肢を選べないとき true */
export function isChoiceDisabled(selected: readonly string[], option: string, rule: SelectionRule): boolean {
  if (rule.mode !== "multiple" || rule.max === undefined) return false;
  if (selected.includes(option) || isExclusive(rule, option)) return false;
  const counted = selected.filter((value) => !isExclusive(rule, value));
  return counted.length >= rule.max;
}

/** option を選んだ（選んでいれば外した）あとの選択状態を返す。元の配列は変えない */
export function toggleChoice(selected: readonly string[], option: string, rule: SelectionRule): string[] {
  if (rule.mode === "single") return [option];

  if (selected.includes(option)) return selected.filter((value) => value !== option);

  // 他と同時に選べない選択肢を選んだら、それだけにする
  if (isExclusive(rule, option)) return [option];

  // 他の選択肢を選んだら、同時に選べない選択肢は外す
  const rest = selected.filter((value) => !isExclusive(rule, value));
  if (rule.max !== undefined && rest.length >= rule.max) return [...selected];
  return [...rest, option];
}

/** 設問の横に出す、選び方の表示 */
export function selectionLabel(rule: SelectionRule): string {
  if (rule.mode === "single") return "1つ選択";
  return rule.max === undefined ? "いくつでも" : `最大${rule.max}つまで`;
}
