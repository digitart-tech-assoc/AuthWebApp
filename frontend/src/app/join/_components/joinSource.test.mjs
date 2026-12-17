import assert from "node:assert/strict";
import { test } from "node:test";
import { SRC_STORAGE_KEY, captureSrc, normalizeSrc, readSrc } from "./joinSource.ts";

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
  };
}

test("英小文字・数字・_ だけにそろえる", () => {
  assert.equal(normalizeSrc("aoyama_flyer_bldg17"), "aoyama_flyer_bldg17");
  assert.equal(normalizeSrc("Aoyama_Flyer"), "aoyama_flyer");
  assert.equal(normalizeSrc("x-post 2027/04"), "xpost202704");
  assert.equal(normalizeSrc("<script>"), "script");
});

test("何も残らない値は null", () => {
  assert.equal(normalizeSrc(""), null);
  assert.equal(normalizeSrc(null), null);
  assert.equal(normalizeSrc("---"), null);
  assert.equal(normalizeSrc("青山"), null);
});

test("最大 64 文字にする", () => {
  assert.equal(normalizeSrc("a".repeat(100)).length, 64);
});

test("最初に来たときの値を残し、後から来た値で上書きしない", () => {
  const storage = memoryStorage();
  captureSrc("?src=aoyama_flyer", storage);
  captureSrc("?src=sagami_booth", storage);
  assert.equal(readSrc(storage), "aoyama_flyer");
});

test("src がない、または不正なら保存しない", () => {
  const storage = memoryStorage();
  captureSrc("", storage);
  captureSrc("?mode=temporary", storage);
  captureSrc("?src=---", storage);
  assert.equal(readSrc(storage), null);
});

test("保存済みの値が崩れていれば null", () => {
  assert.equal(readSrc(memoryStorage({ [SRC_STORAGE_KEY]: "!!!" })), null);
});
