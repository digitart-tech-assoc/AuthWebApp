import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { evaluate } from "./npm-audit.mjs";

const HIGH = "GHSA-aaaa-aaaa-aaaa";
const OTHER = "GHSA-bbbb-bbbb-bbbb";

function advisory(id, severity, name = "pkg") {
	return { name, severity, range: "<1.0.0", title: "test", url: `https://github.com/advisories/${id}` };
}

function report(vulnerabilities) {
	return { auditReportVersion: 2, vulnerabilities };
}

function run(input, ...args) {
	const script = fileURLToPath(new URL("./npm-audit.mjs", import.meta.url));
	return spawnSync(process.execPath, [script, ...args], { input, encoding: "utf8" });
}

for (const severity of ["high", "critical"]) {
	test(`${severity} は失敗にする`, () => {
		const { failures } = evaluate(report({ pkg: { via: [advisory(HIGH, severity)] } }));
		assert.deepEqual(failures.map(({ id }) => id), [HIGH]);
	});
}

for (const severity of ["info", "low", "moderate"]) {
	test(`${severity} は失敗にしない`, () => {
		assert.deepEqual(evaluate(report({ pkg: { via: [advisory(HIGH, severity)] } })).failures, []);
	});
}

test("依存元のパッケージは数えず、元の脆弱性だけを 1 件にする", () => {
	const { failures } = evaluate(report({ parent: { via: ["pkg"] }, pkg: { via: [advisory(HIGH, "high")] } }));
	assert.equal(failures.length, 1);
});

test("除外した ID だけを外し、ほかの脆弱性は失敗にする", () => {
	const result = evaluate(report({ pkg: { via: [advisory(HIGH, "high"), advisory(OTHER, "high")] } }), [HIGH]);
	assert.deepEqual(result.ignored.map(({ id }) => id), [HIGH]);
	assert.deepEqual(result.failures.map(({ id }) => id), [OTHER]);
});

test("該当のない除外を返す", () => {
	assert.deepEqual(evaluate(report({}), [HIGH]).unused, [HIGH]);
});

test("除外の ID の形式が違えばエラーにする", () => {
	assert.throws(() => evaluate(report({}), ["CVE-2026-0001"]), /形式/);
});

test("監査そのものの失敗を、脆弱性なしとして扱わない", () => {
	assert.throws(() => evaluate({ message: "request failed", error: {} }), /request failed/);
});

test("終了コード: 脆弱性なしは 0、脆弱性あり・空の入力は 0 以外", () => {
	const vulnerable = JSON.stringify(report({ pkg: { via: [advisory(HIGH, "high")] } }));
	assert.equal(run(JSON.stringify(report({}))).status, 0);
	assert.equal(run(vulnerable).status, 1);
	assert.equal(run(vulnerable, "--ignore", HIGH).status, 0);
	assert.notEqual(run("").status, 0);
});
