import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const SRC_ROOT = path.resolve(__dirname, "..");

function walkTsFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "test" || entry.name === "offline") continue;
      out.push(...walkTsFiles(full));
    } else if (/\.(ts|tsx)$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

describe("Matsya rebrand guard (D2)", () => {
  it("keeps user-facing ORCA references strictly inside 'powered by ORCA' (excluding E4 trace copy)", () => {
    const offenders: string[] = [];
    const allowedFiles = new Set([
      path.join(SRC_ROOT, "lib", "brand.ts"),
      path.join(SRC_ROOT, "lib", "orca", "trace-copy.ts"), // E4 assistant-name trace + powered-by-ORCA engine note
      path.join(SRC_ROOT, "lib", "orca", "policy-copy.ts"), // F4 legal/policy copy covering Matsya, Sagar Mitra, and ORCA
      path.join(SRC_ROOT, "components", "orca", "PolicyPage.tsx"), // F4 policy SEO metadata
    ]);

    for (const file of walkTsFiles(SRC_ROOT)) {
      if (allowedFiles.has(file)) continue;
      const lines = fs.readFileSync(file, "utf8").split("\n");
      lines.forEach((line, idx) => {
        // Ignore comments and function/identifier declarations like queryORCA
        const trimmed = line.trim();
        if (trimmed.startsWith("//") || trimmed.startsWith("*") || trimmed.startsWith("/*")) return;
        const withoutPoweredBy = line.replace(/powered by ORCA/gi, "");
        const withoutIdentifiers = withoutPoweredBy.replace(/\bqueryORCA\b/g, "");
        if (/\bORCA\b/.test(withoutIdentifiers)) {
          offenders.push(`${path.relative(SRC_ROOT, file)}:${idx + 1}: ${trimmed}`);
        }
      });
    }

    expect(offenders).toEqual([]);
  });
});
