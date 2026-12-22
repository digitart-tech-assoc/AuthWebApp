import assert from "node:assert/strict";
import { test } from "node:test";
import { resolveRootRedirect } from "./rootRedirect.ts";

test("認証コードがなければ入会案内トップへ転送する", () => {
  assert.equal(resolveRootRedirect(), "/join");
  assert.equal(resolveRootRedirect({}), "/join");
  assert.equal(resolveRootRedirect({ code: "" }), "/join");
  assert.equal(resolveRootRedirect({ code: "  " }), "/join");
  assert.equal(resolveRootRedirect({ next: "/profile" }), "/join");
});

test("認証コードがあれば next とともに認証コールバックへ渡す", () => {
  assert.equal(resolveRootRedirect({ code: "abc" }), "/auth/callback?code=abc&next=%2Froles");
  assert.equal(
    resolveRootRedirect({ code: " a&b ", next: "/join/member?x=1" }),
    "/auth/callback?code=a%26b&next=%2Fjoin%2Fmember%3Fx%3D1",
  );
});

test("/ で始まらない next は既定の遷移先に戻す", () => {
  assert.equal(
    resolveRootRedirect({ code: "abc", next: "https://evil.example" }),
    "/auth/callback?code=abc&next=%2Froles",
  );
});
