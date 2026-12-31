import assert from "node:assert/strict";
import { test } from "node:test";
import { ownerCandidates, pickSubAccountOwners } from "./subAccountOwners.ts";

const roles = [
  { role_id: "r-member", membership_type: "member" },
  { role_id: "r-obog", membership_type: "obog" },
  { role_id: "r-sub", membership_type: "sub_user" },
  { role_id: "r-pre", membership_type: "pre_member" },
  { role_id: "r-game", membership_type: null },
];
const members = ["1", "2", "3", "4", "5"].map((user_id) => ({ user_id }));

test("持ち主に選べるのは、member か OB/OG で、sub垢 を持たない人だけ", () => {
  const assignments = { "r-member": ["1", "3"], "r-obog": ["2"], "r-sub": ["3"], "r-pre": ["4"], "r-game": ["5"] };
  assert.deepEqual(ownerCandidates(roles, assignments, members).map((m) => m.user_id), ["1", "2"]);
  assert.deepEqual(ownerCandidates(roles, {}, members), []);
});

test("sub垢 を新しく付ける人の持ち主だけを送る", () => {
  const changes = {
    "r-sub": { added: ["10", "11"], removed: ["12"] },
    "r-game": { added: ["13"], removed: [] },
  };
  const owners = { 10: "1", 12: "2", 13: "2", 14: "2" };
  assert.deepEqual(pickSubAccountOwners(roles, changes, owners), { 10: "1" });
  assert.deepEqual(pickSubAccountOwners(roles, {}, owners), {});
});
