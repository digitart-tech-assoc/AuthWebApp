import assert from "node:assert/strict";
import { test } from "node:test";
import { pushErrorMessage, saveErrorMessage } from "./saveError.ts";

const RETRY = "時間をおいて再度お試しください";
const DO_NOT_SAVE = "更新が終わるまで保存せず、システム管理者に連絡してください";
const UPDATE_BOTH_IDS = "環境変数と DB の両方のロール ID を更新";
const DELETE_AND_SAVE = "不要なロールを削除して保存";

test("原因が分からない失敗は、件数と再試行の案内を出す", () => {
  assert.equal(
    pushErrorMessage({ ok: false, errors: ["secret detail"], role_limit_reached: false, missing_membership_types: [] }),
    `DB保存は完了しましたが、Discordへの反映に失敗しました（1 件）。${RETRY}。`,
  );
  // 502 など、項目のない応答
  assert.equal(pushErrorMessage({ ok: false }), `DB保存は完了しましたが、Discordへの反映に失敗しました。${RETRY}。`);
});

test("ロール数の上限だけのときは、削除して保存する案内を出す", () => {
  const message = pushErrorMessage({ errors: ["x"], role_limit_reached: true });
  assert.ok(message.includes(DELETE_AND_SAVE));
  assert.ok(!message.includes(RETRY));
});

test("会員種別のロールがないときは、種別を示し、再試行を勧めない", () => {
  const types = ["admin", "member", "obog", "sub_user", "pre_member"];
  const message = pushErrorMessage({ errors: types, missing_membership_types: types });
  assert.ok(message.includes("（5 件）"));
  assert.ok(message.includes("会員種別（admin、member、OB/OG、sub垢、pre-member）のロールが Discord に見つかりません"));
  assert.ok(message.includes(`${UPDATE_BOTH_IDS}する必要があるため、${DO_NOT_SAVE}`));
  assert.ok(message.endsWith("更新が終わったら、ページを再読み込みしてから操作してください。"));
  assert.ok(!message.includes(RETRY));
  assert.ok(!message.includes(DELETE_AND_SAVE));
});

test("両方が原因のときは、枠を空ける・作り直す・ID を更新する・再読み込みする・保存する の順に案内する", () => {
  const message = pushErrorMessage({ errors: ["x", "y"], role_limit_reached: true, missing_membership_types: ["member"] });
  assert.ok(message.includes(DO_NOT_SAVE));
  const steps = [
    DO_NOT_SAVE,
    "Discord で直接、不要なロールを削除して枠を空け",
    "会員種別のロールを作り直してから",
    `${UPDATE_BOTH_IDS}してください`,
    "更新が終わったら、ページを再読み込みしてから、Discord で削除したロールを管理画面でも削除して保存してください",
  ];
  const positions = steps.map((step) => message.indexOf(step));
  assert.ok(positions.every((position) => position >= 0));
  assert.deepEqual(positions, positions.toSorted((a, b) => a - b));
  // 上限だけのときの案内（すぐに削除して保存する）は出さない
  assert.ok(!message.includes(DELETE_AND_SAVE));
});

test("画面で扱わない種別の値は表示しない", () => {
  const message = pushErrorMessage({ errors: ["x"], missing_membership_types: ["member", "unknown_type"] });
  assert.ok(message.includes("会員種別のロールが Discord に見つかりません"));
  assert.ok(!message.includes("unknown_type"));
});

test("sub垢 を付けられなかった理由と、対象の人を示す（#364）", () => {
  const members = [{ user_id: "100", username: "sample", display_name: "見本", avatar: null }];
  for (const [reason, expected] of [
    ["owner_required", "持ち主を選んで"],
    ["owner_not_eligible", "member でも OB/OG でもない"],
    ["owner_limit_reached", "すでにサブアカウントがあります"],
    ["has_member_records", "支払いの記録か学生情報"],
    ["former_account", "統合した前のアカウント"],
  ]) {
    const cause = { code: "membership_assignment_invalid", discordId: "100", membershipTypes: ["sub_user"], reason };
    const message = saveErrorMessage(cause, [], members);
    assert.ok(message.includes("見本 さん") && message.includes(expected), message);
  }
});

test("別の push の実行中と、結果が分からないときは、失敗とは別の文言を出す（#180）", () => {
  const running = pushErrorMessage({ ok: false, pending: "in_progress" });
  assert.match(running, /別の反映を実行しているため、Discordへ送信しませんでした/);
  const unknown = pushErrorMessage({ ok: false, pending: "unknown" });
  assert.match(unknown, /反映が続いている可能性がある/);
  for (const message of [running, unknown]) {
    assert.ok(!message.includes("反映に失敗しました"));
    assert.ok(message.includes("数分待ってから"));
    assert.ok(message.includes("再読み込み"));
  }
});
