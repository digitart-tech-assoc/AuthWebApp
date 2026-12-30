export function validateFullName(name: string): boolean {
  if (!name || typeof name !== "string") return false;
  const v = name.trim();
  // Require at least one half-width space between family and given name. Allow additional name parts.
  // Example valid: "山田 太郎", "Smith John Paul"
  const re = /^\S+ \S+(?: \S+)*$/u;
  return re.test(v);
}

export default validateFullName;

export function validateFurigana(furigana: string): boolean {
  if (!furigana || typeof furigana !== "string") return false;
  const v = furigana.trim();
  // Katakana range includes prolonged sound mark ー and ヶ
  const re = /^[\u30A0-\u30FF]+ [\u30A0-\u30FF]+(?: [\u30A0-\u30FF]+)*$/u;
  return re.test(v);
}

/**
 * All available departments (for select dropdown, etc.)
 */
export const ALL_DEPARTMENTS = [
  // Aoyama campus (17 departments)
  "文学部 英米文学科",
  "文学部 フランス文学科",
  "文学部 日本文学科",
  "文学部 史学科",
  "文学部 比較芸術学科",
  "経済学部 経済学科",
  "経済学部 現代経済デザイン学科",
  "法学部 法学科",
  "法学部 ヒューマンライツ学科",
  "経営学部 経営学科",
  "経営学部 マーケティング学科",
  "国際政治経済学部 国際政治学科",
  "国際政治経済学部 国際経済学科",
  "国際政治経済学部 国際コミュニケーション学科",
  "総合文化政策学部 総合文化政策学科",
  "教育人間科学部 教育学科",
  "教育人間科学部 心理学科",
  // Sagamihara campus (10 departments)
  "理工学部 物理科学科",
  "理工学部 数理サイエンス学科",
  "理工学部 化学・生命科学科",
  "理工学部 電気電子工学科",
  "理工学部 機械創造工学科",
  "理工学部 経営システム工学科",
  "理工学部 情報テクノロジー学科",
  "社会情報学部 社会情報学科",
  "地球社会共生学部 地球社会共生学科",
  "コミュニティ人間科学部 コミュニティ人間科学科",
  // 2027年度新設。学生番号の学科コードが未確認のため DEPARTMENTS_FOR_CODE には含めない
  "統計データサイエンス学環",
  // Graduate schools (一覧)
  "文学研究科 英米文学専攻",
  "文学研究科 フランス文学・語学専攻",
  "文学研究科 日本文学・日本語専攻",
  "文学研究科 史学専攻",
  "文学研究科 比較芸術学専攻",
  "教育人間科学研究科 教育学専攻",
  "教育人間科学研究科 心理学専攻",
  "経済学研究科 経済学専攻",
  "経済学研究科 公共・地域マネジメント専攻",
  "法学研究科 私法専攻",
  "法学研究科 公法専攻",
  "法学研究科 ビジネス法務専攻",
  "経営学研究科 経営学専攻",
  "国際政治経済学研究科 国際政治学専攻",
  "国際政治経済学研究科 国際経済学専攻",
  "国際政治経済学研究科 国際コミュニケーション専攻",
  "総合文化政策学研究科 文化創造マネジメント専攻",
  "総合文化政策学研究科 総合文化政策学専攻",
  "理工学研究科 理工学専攻（基礎科学コース）",
  "理工学研究科 理工学専攻（化学コース）",
  "理工学研究科 理工学専攻（機能物質創成コース）",
  "理工学研究科 理工学専攻（生命科学コース）",
  "理工学研究科 理工学専攻（電気電子工学コース）",
  "理工学研究科 理工学専攻（機械創造コース）",
  "理工学研究科 理工学専攻（知能情報コース）",
  "理工学研究科 理工学専攻（マネジメントテクノロジーコース）",
  "社会情報学研究科 社会情報学専攻（社会情報学コース）",
  "社会情報学研究科 社会情報学専攻（ヒューマンイノベーションコース）",
  // Professional graduate schools (専門職大学院)
  "国際マネジメント研究科 国際マネジメント専攻（MBA）",
  "法務研究科",
  "会計プロフェッション研究科 会計プロフェッション専攻（専門職学位課程）",
  // Doctoral programs (博士・博士後期課程)
  "国際マネジメント研究科 国際マネジメントサイエンス専攻（Ph.D., D.B.A.）",
  "会計プロフェッション研究科 プロフェッショナル会計学専攻（博士後期課程）",
];

/**
 * 学部学科の読み（ひらがなでの絞り込みに使う）。
 * キーは ALL_DEPARTMENTS の名前を空白・中黒・かっこで区切った単位。かなと英字だけの単位は省略できる。
 */
const DEPARTMENT_READINGS: Record<string, string> = {
  "文学部": "ぶんがくぶ",
  "英米文学科": "えいべいぶんがっか",
  "フランス文学科": "ふらんすぶんがっか",
  "日本文学科": "にほんぶんがっか",
  "史学科": "しがっか",
  "比較芸術学科": "ひかくげいじゅつがっか",
  "経済学部": "けいざいがくぶ",
  "経済学科": "けいざいがっか",
  "現代経済デザイン学科": "げんだいけいざいでざいんがっか",
  "法学部": "ほうがくぶ",
  "法学科": "ほうがっか",
  "ヒューマンライツ学科": "ひゅーまんらいつがっか",
  "経営学部": "けいえいがくぶ",
  "経営学科": "けいえいがっか",
  "マーケティング学科": "まーけてぃんぐがっか",
  "国際政治経済学部": "こくさいせいじけいざいがくぶ",
  "国際政治学科": "こくさいせいじがっか",
  "国際経済学科": "こくさいけいざいがっか",
  "国際コミュニケーション学科": "こくさいこみゅにけーしょんがっか",
  "総合文化政策学部": "そうごうぶんかせいさくがくぶ",
  "総合文化政策学科": "そうごうぶんかせいさくがっか",
  "教育人間科学部": "きょういくにんげんかがくぶ",
  "教育学科": "きょういくがっか",
  "心理学科": "しんりがっか",
  "理工学部": "りこうがくぶ",
  "物理科学科": "ぶつりかがっか",
  "数理サイエンス学科": "すうりさいえんすがっか",
  "化学": "かがく",
  "生命科学科": "せいめいかがっか",
  "電気電子工学科": "でんきでんしこうがっか",
  "機械創造工学科": "きかいそうぞうこうがっか",
  "経営システム工学科": "けいえいしすてむこうがっか",
  "情報テクノロジー学科": "じょうほうてくのろじーがっか",
  "社会情報学部": "しゃかいじょうほうがくぶ",
  "社会情報学科": "しゃかいじょうほうがっか",
  "地球社会共生学部": "ちきゅうしゃかいきょうせいがくぶ",
  "地球社会共生学科": "ちきゅうしゃかいきょうせいがっか",
  "コミュニティ人間科学部": "こみゅにてぃにんげんかがくぶ",
  "コミュニティ人間科学科": "こみゅにてぃにんげんかがっか",
  "統計データサイエンス学環": "とうけいでーたさいえんすがっかん",
  "文学研究科": "ぶんがくけんきゅうか",
  "英米文学専攻": "えいべいぶんがくせんこう",
  "フランス文学": "ふらんすぶんがく",
  "語学専攻": "ごがくせんこう",
  "日本文学": "にほんぶんがく",
  "日本語専攻": "にほんごせんこう",
  "史学専攻": "しがくせんこう",
  "比較芸術学専攻": "ひかくげいじゅつがくせんこう",
  "教育人間科学研究科": "きょういくにんげんかがくけんきゅうか",
  "教育学専攻": "きょういくがくせんこう",
  "心理学専攻": "しんりがくせんこう",
  "経済学研究科": "けいざいがくけんきゅうか",
  "経済学専攻": "けいざいがくせんこう",
  "公共": "こうきょう",
  "地域マネジメント専攻": "ちいきまねじめんとせんこう",
  "法学研究科": "ほうがくけんきゅうか",
  "私法専攻": "しほうせんこう",
  "公法専攻": "こうほうせんこう",
  "ビジネス法務専攻": "びじねすほうむせんこう",
  "経営学研究科": "けいえいがくけんきゅうか",
  "経営学専攻": "けいえいがくせんこう",
  "国際政治経済学研究科": "こくさいせいじけいざいがくけんきゅうか",
  "国際政治学専攻": "こくさいせいじがくせんこう",
  "国際経済学専攻": "こくさいけいざいがくせんこう",
  "国際コミュニケーション専攻": "こくさいこみゅにけーしょんせんこう",
  "総合文化政策学研究科": "そうごうぶんかせいさくがくけんきゅうか",
  "文化創造マネジメント専攻": "ぶんかそうぞうまねじめんとせんこう",
  "総合文化政策学専攻": "そうごうぶんかせいさくがくせんこう",
  "理工学研究科": "りこうがくけんきゅうか",
  "理工学専攻": "りこうがくせんこう",
  "基礎科学コース": "きそかがくこーす",
  "化学コース": "かがくこーす",
  "機能物質創成コース": "きのうぶっしつそうせいこーす",
  "生命科学コース": "せいめいかがくこーす",
  "電気電子工学コース": "でんきでんしこうがくこーす",
  "機械創造コース": "きかいそうぞうこーす",
  "知能情報コース": "ちのうじょうほうこーす",
  "社会情報学研究科": "しゃかいじょうほうがくけんきゅうか",
  "社会情報学専攻": "しゃかいじょうほうがくせんこう",
  "社会情報学コース": "しゃかいじょうほうがくこーす",
  "国際マネジメント研究科": "こくさいまねじめんとけんきゅうか",
  "国際マネジメント専攻": "こくさいまねじめんとせんこう",
  "法務研究科": "ほうむけんきゅうか",
  "会計プロフェッション研究科": "かいけいぷろふぇっしょんけんきゅうか",
  "会計プロフェッション専攻": "かいけいぷろふぇっしょんせんこう",
  "専門職学位課程": "せんもんしょくがくいかてい",
  "国際マネジメントサイエンス専攻": "こくさいまねじめんとさいえんすせんこう",
  "プロフェッショナル会計学専攻": "ぷろふぇっしょなるかいけいがくせんこう",
  "博士後期課程": "はくしこうきかてい",
};

/**
 * Student ID code → available departments mapping
 *
 * 学生番号の先頭1文字は課程を表す（メールアドレスの先頭文字にも対応する）。
 * - 1: 学部（a）
 * - 2: 短期大学（b）※推定。学科コードは未確認のため対応表には含めない
 * - 3: 大学院 修士・博士前期課程（c）
 * - 4: 大学院 博士・博士後期課程（d）
 * - S: 専門職大学院（s）
 * 出典:
 * - https://www.aim.aoyama.ac.jp/mail/aoyama-mail/m365/
 * - https://www.aoyama.ac.jp/wp-content/uploads/2023/02/freshman_toeic_ID4keta-1.pdf
 * - https://www.aoyama.ac.jp/wp-content/uploads/2018/04/graduate_abs_2018.pdf（33ページ）
 */
const DEPARTMENTS_FOR_CODE = {
  // Aoyama campus
  "113": ["文学部 英米文学科"],
  "114": ["文学部 フランス文学科"],
  "115": ["文学部 日本文学科"],
  "116": ["文学部 史学科"],
  "118": ["文学部 比較芸術学科"],
  "121": ["経済学部 経済学科",],
  "122": ["経済学部 現代経済デザイン学科"],
  "131": ["法学部 法学科"],
  "132": ["法学部 ヒューマンライツ学科"],
  "141": ["経営学部 経営学科"],
  "142": ["経営学部 マーケティング学科"],
  "161": ["国際政治経済学部 国際政治学科"],
  "162": ["国際政治経済学部 国際経済学科"],
  "164": ["国際政治経済学部 国際コミュニケーション学科"],
  "171": ["総合文化政策学部 総合文化政策学科"],
  "191": ["教育人間科学部 教育学科"],
  "192": ["教育人間科学部 心理学科"],
  // Sagamihara campus
  "152": ["理工学部 化学・生命科学科"],
  "154": ["理工学部 電気電子工学科"],
  "156": ["理工学部 機械創造工学科"],
  "157": ["理工学部 経営システム工学科"],
  "158": ["理工学部 情報テクノロジー学科"],
  "159": ["理工学部 物理科学科"],
  "15A": ["理工学部 数理サイエンス学科"],
  "181": ["社会情報学部 社会情報学科"],
  "1A1": ["地球社会共生学部 地球社会共生学科"],
  "1B1": ["コミュニティ人間科学部 コミュニティ人間科学科"],
  // 大学院（学生番号が '3' で始まるもの）
  "3": [
    "文学研究科 英米文学専攻",
    "文学研究科 フランス文学・語学専攻",
    "文学研究科 日本文学・日本語専攻",
    "文学研究科 史学専攻",
    "文学研究科 比較芸術学専攻",
    "教育人間科学研究科 教育学専攻",
    "教育人間科学研究科 心理学専攻",
    "経済学研究科 経済学専攻",
    "経済学研究科 公共・地域マネジメント専攻",
    "法学研究科 私法専攻",
    "法学研究科 公法専攻",
    "法学研究科 ビジネス法務専攻",
    "経営学研究科 経営学専攻",
    "国際政治経済学研究科 国際政治学専攻",
    "国際政治経済学研究科 国際経済学専攻",
    "国際政治経済学研究科 国際コミュニケーション専攻",
    "総合文化政策学研究科 文化創造マネジメント専攻",
    "総合文化政策学研究科 総合文化政策学専攻",
    "理工学研究科 理工学専攻（基礎科学コース）",
    "理工学研究科 理工学専攻（化学コース）",
    "理工学研究科 理工学専攻（機能物質創成コース）",
    "理工学研究科 理工学専攻（生命科学コース）",
    "理工学研究科 理工学専攻（電気電子工学コース）",
    "理工学研究科 理工学専攻（機械創造コース）",
    "理工学研究科 理工学専攻（知能情報コース）",
    "理工学研究科 理工学専攻（マネジメントテクノロジーコース）",
    "社会情報学研究科 社会情報学専攻（社会情報学コース）",
    "社会情報学研究科 社会情報学専攻（ヒューマンイノベーションコース）",
  ],
  "356": [
    "理工学研究科 理工学専攻（基礎科学コース）",
    "理工学研究科 理工学専攻（化学コース）",
    "理工学研究科 理工学専攻（機能物質創成コース）",
    "理工学研究科 理工学専攻（生命科学コース）",
    "理工学研究科 理工学専攻（電気電子工学コース）",
    "理工学研究科 理工学専攻（機械創造コース）",
    "理工学研究科 理工学専攻（知能情報コース）",
    "理工学研究科 理工学専攻（マネジメントテクノロジーコース）",
  ],
  // 博士・博士後期課程（学生番号が '4' で始まるもの）
  "4E2": ["国際マネジメント研究科 国際マネジメントサイエンス専攻（Ph.D., D.B.A.）"],
  "4F1": ["会計プロフェッション研究科 プロフェッショナル会計学専攻（博士後期課程）"],
  // 専門職大学院（学生番号が 'S' で始まるもの）
  "S11": ["国際マネジメント研究科 国際マネジメント専攻（MBA）"],
  "S21": ["法務研究科"], // 2018年廃止
  "S31": ["会計プロフェッション研究科 会計プロフェッション専攻（専門職学位課程）"],
};

/**
 * Extract departments from student ID based on code.
 * Supports multiple formats:
 * - Full format: A + 7 digits (e.g., "A1812345")
 * - Numeric only: 7 digits (e.g., "1812345")
 * - Code only: 3 digits (e.g., "181")
 * @param studentId - The student ID
 * @returns Array of available department names or null if code not mapped
 */
export function getDepartmentsFromStudentId(studentId: string): string[] | null {
  if (!studentId) return null;

  // Normalize: remove leading 'A' if present, uppercase and trim
  const normalized = studentId.toUpperCase().replace(/^A/, "").trim();
  if (normalized.length === 0) return null;

  // Use prefix matching: take up to first 3 characters but allow shorter prefixes
  const prefix = normalized.slice(0, Math.min(3, normalized.length));

  // Collect departments for all codes that start with the prefix (forward match)
  const matches: string[] = [];
  for (const key of Object.keys(DEPARTMENTS_FOR_CODE)) {
    if (key.startsWith(prefix)) {
      const list = DEPARTMENTS_FOR_CODE[key as keyof typeof DEPARTMENTS_FOR_CODE];
      if (Array.isArray(list)) matches.push(...list);
    }
  }

  if (matches.length === 0) return null;

  // Deduplicate while preserving order
  const deduped: string[] = [];
  const seen = new Set<string>();
  for (const d of matches) {
    if (!seen.has(d)) {
      seen.add(d);
      deduped.push(d);
    }
  }

  return deduped;
}

/** 学生番号の課程（先頭の文字）を返す。旧形式（A + 7 桁、7 桁の数字）は学部とみなす。空なら null */
function courseOf(studentNumber: string): string | null {
  const number = studentNumber.trim().toUpperCase();
  return /^A|^\d{7}$/.test(number) ? "1" : number[0] ?? null;
}

/**
 * 学生番号を入力したときの学部学科を返す。番号から 1 つに決まればその学部学科、
 * 保存済みの番号と課程が変わり、学部学科が保存済みのままなら空（選び直してもらう）、それ以外は今の値（#359）。
 */
export function departmentForNumber(
  studentNumber: string,
  current: string,
  saved: { student_number: string; department: string },
): string {
  const candidates = getDepartmentsFromStudentId(studentNumber);
  if (candidates?.length === 1) return candidates[0];
  const course = courseOf(studentNumber);
  const savedCourse = courseOf(saved.student_number);
  const courseChanged = course !== null && savedCourse !== null && course !== savedCourse;
  return courseChanged && current === saved.department ? "" : current;
}

// 全角・半角と大文字・小文字の違いを無視して比べる
const normalizeForSearch = (value: string) => value.normalize("NFKC").toLowerCase();

// ひらがなとカタカナの違いも無視して読みを比べる
const normalizeReading = (value: string) =>
  normalizeForSearch(value).replace(/[ァ-ヶ]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) - 0x60));

/** 学部学科の読みを、学部名・学科名などの単位ごとに返す */
export function getDepartmentReadings(department: string): string[] {
  return department
    .split(/[\s・（）]+/)
    .filter(Boolean)
    .map((part) => normalizeReading(DEPARTMENT_READINGS[part] ?? part));
}

// かな 1 文字のローマ字。行ごとに「あいうえお」の順で並べる
const ROMAJI_ROWS: [kana: string, consonant: string, vowels?: string][] = [
  ["あいうえお", ""],
  ["かきくけこ", "k"],
  ["がぎぐげご", "g"],
  ["さしすせそ", "s"],
  ["ざじずぜぞ", "z"],
  ["たちつてと", "t"],
  ["だぢづでど", "d"],
  ["なにぬねの", "n"],
  ["はひふへほ", "h"],
  ["ばびぶべぼ", "b"],
  ["ぱぴぷぺぽ", "p"],
  ["まみむめも", "m"],
  ["やゆよ", "y", "auo"],
  ["らりるれろ", "r"],
  ["わを", "w", "ao"],
];

// 上の表の規則に当てはまらない綴り
const ROMAJI_EXTRAS: Record<string, string[]> = {
  し: ["shi"],
  ち: ["chi"],
  つ: ["tsu"],
  じ: ["ji"],
  ふ: ["fu"],
  ん: ["nn", "n"],
  ー: ["-"],
  てぃ: ["thi", "ti"],
  でぃ: ["dhi", "di"],
  ふぁ: ["fa"],
  ふぃ: ["fi"],
  ふぇ: ["fe"],
  ふぉ: ["fo"],
  しぇ: ["she", "sye"],
  じぇ: ["je", "zye"],
  ちぇ: ["che", "tye"],
};

const ROMAJI = new Map<string, string[]>(Object.entries(ROMAJI_EXTRAS));
const addRomaji = (kana: string, ...spellings: string[]) =>
  ROMAJI.set(kana, [...(ROMAJI.get(kana) ?? []), ...spellings]);

for (const [kana, consonant, vowels = "aiueo"] of ROMAJI_ROWS) {
  [...kana].forEach((ch, index) => addRomaji(ch, consonant + vowels[index]));
  // 「きゃ」などの拗音。い段のかなに小さい「ゃゅょ」が付く
  if (consonant !== "" && vowels === "aiueo") {
    ["ゃa", "ゅu", "ょo"].forEach(([small, vowel]) => addRomaji(kana[1] + small, `${consonant}y${vowel}`));
  }
}
["ゃa", "ゅu", "ょo"].forEach(([small, vowel]) => {
  addRomaji(`し${small}`, `sh${vowel}`);
  addRomaji(`ち${small}`, `ch${vowel}`);
  addRomaji(`じ${small}`, `j${vowel}`, `jy${vowel}`);
});
["ぁa", "ぃi", "ぅu", "ぇe", "ぉo", "ゃya", "ゅyu", "ょyo", "っtu", "っtsu"].forEach((entry) => {
  addRomaji(entry[0], `x${entry.slice(1)}`, `l${entry.slice(1)}`);
});

/**
 * 入力した文字が読みの先頭に一致するかを返す。かなとローマ字が混ざっていてもよい。
 * 日本語入力の変換途中（「じょうh」など）でも使うため、ローマ字は綴りの途中でも一致とみなす。
 */
function matchesReading(input: string, reading: string): boolean {
  if (input === "") return true;
  if (reading === "") return false;
  if (input[0] === reading[0] && matchesReading(input.slice(1), reading.slice(1))) return true;
  // 「っ」は次の子音を重ねて表す（「がっか」→ gakka）
  if (reading[0] === "っ" && /[a-z]/.test(input[0])) {
    const rest = input.slice(1);
    if ((rest === "" || rest[0] === input[0]) && matchesReading(rest || input, reading.slice(1))) return true;
  }
  return [2, 1].some((length) =>
    (ROMAJI.get(reading.slice(0, length)) ?? []).some((spelling) =>
      input.length < spelling.length
        ? spelling.startsWith(input)
        : input.startsWith(spelling) && matchesReading(input.slice(spelling.length), reading.slice(length)),
    ),
  );
}

/**
 * 入力した文字で学部学科を絞り込む。空白で区切った語すべてに一致するものだけを返す
 * （例: 「理工 情報」→ 理工学部 情報テクノロジー学科 など）。空のときはすべて返す。
 *
 * 語は、名前の一部に含まれるか、学部名・学科名などの読み（かな・ローマ字）の先頭に一致すればよい
 * （例: 「じょうほう」「ｊｏｕｈｏｕ」→ 情報テクノロジー学科。社会情報学部は読みの途中なので含めない）。
 */
export function filterDepartments(query: string, departments: readonly string[] = ALL_DEPARTMENTS): string[] {
  const words = normalizeForSearch(query)
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => ({ name: word, reading: normalizeReading(word) }));
  return departments.filter((department) => {
    const name = normalizeForSearch(department);
    const parts = getDepartmentReadings(department);
    // 「りこうがくぶじょうほう」のように続けて入力しても一致させる。「がっか」は「がくか」でも一致させる
    const readings = parts
      .map((_, index) => parts.slice(index).join(""))
      .flatMap((reading) => [reading, reading.replace(/がっ/g, "がく")]);
    return words.every(
      (word) => name.includes(word.name) || readings.some((reading) => matchesReading(word.reading, reading)),
    );
  });
}
