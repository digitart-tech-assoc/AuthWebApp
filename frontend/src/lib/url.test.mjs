import assert from "node:assert/strict";
import { test } from "node:test";
import { isSameOriginPost, resolveSameSiteUrl } from "./url.ts";

const BASE = "https://auth.example.com";

test("自サイト内のパスは絶対 URL にする", () => {
  assert.equal(resolveSameSiteUrl("/", BASE), `${BASE}/`);
  assert.equal(resolveSameSiteUrl("/join/member", BASE), `${BASE}/join/member`);
  assert.equal(resolveSameSiteUrl("/join/form?mode=temporary#top", BASE), `${BASE}/join/form?mode=temporary#top`);
  assert.equal(resolveSameSiteUrl("/login?next=https://evil.example", BASE), `${BASE}/login?next=https://evil.example`);
});

test("外部サイトになる値は拒否する", () => {
  const rejected = [
    "@evil.example",
    ".evil.example",
    ":pass@evil.example",
    "//evil.example",
    "///evil.example",
    "/\\evil.example",
    "/\t/evil.example",
    "/\n/evil.example",
    "https://evil.example",
    "javascript:alert(1)",
  ];
  for (const path of rejected) {
    assert.equal(resolveSameSiteUrl(path, BASE), null, JSON.stringify(path));
  }
});

test("「/」で始まらない値と、URL として解釈できない値は拒否する", () => {
  for (const path of ["", "roles", " /roles", "//", "//[", "//host:99999"]) {
    assert.equal(resolveSameSiteUrl(path, BASE), null, JSON.stringify(path));
  }
});

test("正規化で「//」から始まるパスになっても、自サイトの URL のままにする", () => {
  assert.equal(new URL(resolveSameSiteUrl("/.//evil.example", BASE)).origin, BASE);
});

test("自サイトの画面からの POST だけを受け付ける", () => {
  const check = (headers) => isSameOriginPost(new Headers(headers));
  assert.equal(check({ origin: BASE, host: "auth.example.com" }), true);
  assert.equal(check({ origin: BASE, host: "internal:3000", "x-forwarded-host": "auth.example.com" }), true);
  assert.equal(check({ origin: "https://evil.example", host: "auth.example.com" }), false);
  assert.equal(check({ origin: "null", host: "auth.example.com" }), false);
  assert.equal(check({ host: "auth.example.com" }), false);
});
