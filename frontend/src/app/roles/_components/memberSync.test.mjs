import assert from "node:assert/strict";
import { test } from "node:test";
import { rebaseAssignments, replaceSyncedAssignments, syncAndNotify } from "./memberSync.ts";

/** 同期の結果を渡して実行し、知らせた回数と戻り値を返す */
async function run(result) {
  let notified = 0;
  const returned = await syncAndNotify(
    async () => result,
    () => {
      notified += 1;
    },
  );
  assert.equal(returned, result);
  return notified;
}

test("同期に成功したら、ロール一覧側へ 1 回だけ知らせる", async () => {
  assert.equal(await run({ ok: true, data: { operator_is_admin: true } }), 1);
  // 操作者を判定できないとき（null）は、admin のままとして扱う
  assert.equal(await run({ ok: true, data: { operator_is_admin: null } }), 1);
});

test("同期で操作者が admin でなくなったら知らせない", async () => {
  assert.equal(await run({ ok: true, data: { operator_is_admin: false } }), 0);
});

test("同期に失敗したら知らせない", async () => {
  assert.equal(await run({ ok: false, reason: "sync-failed" }), 0);
  let notified = 0;
  await assert.rejects(
    syncAndNotify(
      async () => {
        throw new Error("network");
      },
      () => {
        notified += 1;
      },
    ),
  );
  assert.equal(notified, 0);
});

test("同期の結果を、ロール一覧側へ渡す", async () => {
  const data = { operator_is_admin: true, assignment_sync: { role_ids: ["admin"], added: 0, removed: 1 } };
  let received;
  await syncAndNotify(
    async () => ({ ok: true, data }),
    (value) => {
      received = value;
    },
  );
  assert.equal(received, data);
});

test("同期したロールの割当だけを置き換え、保存していない変更は残す", () => {
  const current = { admin: ["1", "2"], bot: ["9"], game: ["1", "unsaved"] };
  const fetched = { admin: ["2"], game: ["1"], other: ["5"] };

  const next = replaceSyncedAssignments(current, fetched, ["admin", "bot"]);

  // 全員が外れたロールは、取り直した割当に含まれない
  assert.deepEqual(next, { admin: ["2"], bot: [], game: ["1", "unsaved"] });
  assert.deepEqual(current.admin, ["1", "2"]);
});

test("保存の後に取り直すと、Backend が一緒に外した割当も画面から消える", () => {
  const saved = { member: [], obog: ["1"], grade: ["1", "2"] };
  const fetched = { obog: ["1"], grade: ["2"] };

  assert.deepEqual(rebaseAssignments(saved, saved, fetched), { member: [], obog: ["1"], grade: ["2"] });
});

test("保存の後に画面で加えた変更は、取り直しても残る", () => {
  const saved = { grade: ["1", "2"], game: ["1", "3"] };
  const current = { grade: ["1", "2", "4"], game: ["3"], added: ["5"] };
  const fetched = { grade: ["2"], game: ["1", "3", "9"] };

  assert.deepEqual(rebaseAssignments(current, saved, fetched), { grade: ["2", "4"], game: ["3", "9"], added: ["5"] });
});
