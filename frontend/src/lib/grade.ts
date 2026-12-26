// 役割: 学生番号の課程で選べる学年（#350）。上限は Backend の app/core/grade.py と同じにする

const MAX_GRADE_BY_COURSE: Record<string, number> = { "1": 4, "3": 2, "4": 3 };
const MAX_GRADE = 4;

/** 学生番号の課程（先頭の文字）で選べる学年の一覧を返す。課程が分からない番号では 1〜4 を返す */
export function gradeOptions(studentNumber: string): number[] {
  const number = studentNumber.trim();
  const max = number.length === 8 ? (MAX_GRADE_BY_COURSE[number[0]] ?? MAX_GRADE) : MAX_GRADE;
  return Array.from({ length: max }, (_, i) => i + 1);
}
