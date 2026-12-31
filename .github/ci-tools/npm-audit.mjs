// npm audit の結果を読み、high 以上の脆弱性があれば失敗させる（#270）
// npm audit には脆弱性を 1 件ずつ除外する機能がないため、ここで判定する。
//
// 使い方: npm audit --json --audit-level=none | node npm-audit.mjs [--ignore GHSA-xxxx-xxxx-xxxx ...]
import { text } from "node:stream/consumers";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const FAIL_SEVERITIES = new Set(["high", "critical"]);
const GHSA_ID = /^GHSA(-[0-9a-z]{4}){3}$/;

/** 失敗させる脆弱性、除外した脆弱性、該当のなかった除外の指定を返す。 */
export function evaluate(report, ignoredIds = []) {
	const invalid = ignoredIds.filter((id) => !GHSA_ID.test(id));
	if (invalid.length > 0) {
		throw new Error(`除外の ID の形式が正しくありません: ${invalid.join(", ")}`);
	}
	// レジストリに接続できなかったときなどは vulnerabilities がない。脆弱性なしと区別する
	if (report?.auditReportVersion !== 2 || !report.vulnerabilities) {
		throw new Error(`npm audit の結果を読めません: ${report?.message ?? "形式が想定と異なります"}`);
	}

	const advisories = new Map();
	for (const { via } of Object.values(report.vulnerabilities)) {
		for (const advisory of via) {
			// 文字列は、脆弱性のある依存パッケージの名前。元の脆弱性はそのパッケージの側に載る
			if (typeof advisory === "string") continue;
			const id = advisory.url.split("/").at(-1);
			advisories.set(`${advisory.name} ${id}`, { ...advisory, id });
		}
	}

	const severe = [...advisories.values()].filter(({ severity }) => FAIL_SEVERITIES.has(severity));
	return {
		failures: severe.filter(({ id }) => !ignoredIds.includes(id)),
		ignored: severe.filter(({ id }) => ignoredIds.includes(id)),
		unused: ignoredIds.filter((id) => !severe.some((advisory) => advisory.id === id)),
	};
}

async function main() {
	const { values } = parseArgs({ options: { ignore: { type: "string", multiple: true, default: [] } } });
	const { failures, ignored, unused } = evaluate(JSON.parse(await text(process.stdin)), values.ignore);

	for (const { name, id } of ignored) console.log(`除外: ${name} ${id}`);
	for (const id of unused) console.log(`::warning::${id} は見つかりませんでした。--ignore から消してください`);
	for (const { name, severity, range, title, url } of failures) {
		console.log(`::error::${name} (${severity}, ${range}): ${title} ${url}`);
	}
	if (failures.length > 0) process.exitCode = 1;
	else console.log("high 以上の脆弱性はありません（除外したものを除く）");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
