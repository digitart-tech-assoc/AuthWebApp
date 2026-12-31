import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { test } from "node:test";

// Next.js に依存するモジュールを差し替え、"@/" を src/ に解決する
const stubs = {
  "@/lib/backendAuth": "export const getBackendAuthorizationHeader = async () => globalThis.testAuthorization;",
  "@/lib/backendFetch": "export const backendFetch = (...args) => globalThis.testFetch(...args);",
};
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier in stubs) {
      return { url: `data:text/javascript,${encodeURIComponent(stubs[specifier])}`, shortCircuit: true };
    }
    if (specifier.startsWith("@/")) {
      return nextResolve(new URL(`../${specifier.slice(2)}.ts`, import.meta.url).href, context);
    }
    return nextResolve(specifier, context);
  },
});
const { checkEligibility, submitStudentProfile, updateStudentProfile } = await import("./studentRegistration.ts");

test("未ログインのときはエラーを送出せず null を返す", async () => {
  globalThis.testAuthorization = null;
  globalThis.testFetch = () => assert.fail("Backend を呼び出してはいけない");
  assert.equal(await checkEligibility(), null);
});

test("ログイン済みのときは Backend の判定結果を返す", async () => {
  const result = { is_discord_linked: true, is_pre_member: true, is_paid: true, can_register: true };
  globalThis.testAuthorization = "Bearer dummy";
  globalThis.testFetch = async () => Response.json(result);
  assert.deepEqual(await checkEligibility(), result);
});

test("ほかの人が登録済みの学生番号と、入学年度の前の学生番号で、別の文言を返す", async () => {
  globalThis.testAuthorization = "Bearer dummy";
  const respond = (detail) => {
    globalThis.testFetch = async () => Response.json({ detail }, { status: 409 });
  };

  respond({ code: "student_number_taken" });
  for (const save of [submitStudentProfile, updateStudentProfile]) {
    const result = await save({});
    assert.equal(result.ok, false);
    assert.match(result.error, /別の Discord アカウントで登録されています.*管理者に連絡/);
  }

  respond("Backend の文言");
  assert.match((await updateStudentProfile({})).error, /4 月 1 日から登録できます/);
});
