import assert from "node:assert/strict";
import { test } from "node:test";
import { canEditStudentProfile, hasMemberPrivilege, isAdmin, roleLabel } from "./permissions.ts";

test("管理者と判定するのは admin だけ", () => {
  assert.equal(isAdmin("admin"), true);
  for (const role of ["member", "sub_user", "obog", "pre_member", "none", null]) {
    assert.equal(isAdmin(role), false, String(role));
  }
});

test("会員向け機能は member / sub_user / obog / admin が使える", () => {
  for (const role of ["member", "sub_user", "obog", "admin"]) {
    assert.equal(hasMemberPrivilege(role), true, role);
  }
  for (const role of ["pre_member", "none", "unknown", null, undefined]) {
    assert.equal(hasMemberPrivilege(role), false, String(role));
  }
});

test("学生プロフィールは member / obog / admin が編集でき、sub_user は編集できない", () => {
  for (const role of ["member", "obog", "admin"]) {
    assert.equal(canEditStudentProfile(role), true, role);
  }
  for (const role of ["sub_user", "pre_member", "none", "unknown", null, undefined]) {
    assert.equal(canEditStudentProfile(role), false, String(role));
  }
});

test("権限の表示名を返し、権限がなければ null を返す", () => {
  assert.equal(roleLabel("admin"), "管理者");
  assert.equal(roleLabel("member"), "メンバー");
  assert.equal(roleLabel("sub_user"), "サブアカウント");
  assert.equal(roleLabel("obog"), "OB/OG");
  assert.equal(roleLabel("pre_member"), "入会予定メンバー");
  for (const role of ["none", "unknown", null, undefined]) {
    assert.equal(roleLabel(role), null, String(role));
  }
});
