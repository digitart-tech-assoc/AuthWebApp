import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { trialErrorMessage } from "./trialMessages.ts";

test("code から文言を決め、Backend の文言は出さない", () => {
	const message = trialErrorMessage(409, { detail: { code: "has_sub_accounts", message: "backend detail" } });
	assert.match(message, /^エラー: サブアカウントを持つ/);
	assert.doesNotMatch(message, /backend/);
});

test("知らない応答では、HTTP ステータスだけを示す", () => {
	for (const body of [null, {}, { detail: "backend detail" }, { detail: { code: "toString" } }, { detail: { code: 1 } }]) {
		assert.equal(trialErrorMessage(502, body), "エラー: 失敗しました（HTTP 502）");
	}
});

test("Backend が返すすべての code に文言がある", () => {
	const read = (path) => readFileSync(new URL(`../../../../backend/app/${path}`, import.meta.url), "utf8");
	const source = read("db/dev_trial_repository.py") + read("services/dev_trial.py");
	const codes = [...source.matchAll(/(?:DevTrialError\(|_error\(\d+, )"(\w+)"/g)].map((match) => match[1]);
	assert.ok(new Set(codes).size >= 11);
	for (const code of codes) assert.doesNotMatch(trialErrorMessage(409, { detail: { code } }), /HTTP/, code);
});
