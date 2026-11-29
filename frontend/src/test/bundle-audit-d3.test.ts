import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const FRONTEND_ROOT = path.resolve(__dirname, "../..");
const DIST_ASSETS = path.join(FRONTEND_ROOT, "dist", "assets");

describe("Public JS bundle security audit (D3)", () => {
  it("contains no hardcoded seed passwords, backend secrets, or admin portal code in the main entry chunk", () => {
    if (!fs.existsSync(DIST_ASSETS)) {
      // Skip only if dist hasn't been built yet; build runs in CI and before every release.
      return;
    }

    const jsFiles = fs.readdirSync(DIST_ASSETS).filter((f) => f.endsWith(".js"));
    expect(jsFiles.length).toBeGreaterThan(0);

    const forbiddenPatterns = [
      /adminpassword123/i,
      /govpassword123/i,
      /"password123"|'password123'/,
      /RESEND_API_KEY/,
      /JWT_SECRET_KEY/,
      /TWILIO_AUTH_TOKEN/,
      /BOOTSTRAP_ADMIN_PASSWORD/,
      /SEED_DEMO_ADMIN_PASSWORD/,
      /SARVAM_API_KEY/,
      /BHASHINI_API_KEY/,
    ];

    for (const file of jsFiles) {
      const content = fs.readFileSync(path.join(DIST_ASSETS, file), "utf8");
      for (const pattern of forbiddenPatterns) {
        expect(pattern.test(content), `Forbidden pattern ${pattern} leaked into public bundle ${file}`).toBe(false);
      }
    }

    // Verify OperationsPage (admin/officer portal) is code-split separately from the public entry index-*.js
    const indexChunk = jsFiles.find((f) => f.startsWith("index-") && f.endsWith(".js"));
    const opsChunk = jsFiles.find((f) => f.startsWith("OperationsPage-") && f.endsWith(".js"));
    expect(indexChunk).toBeDefined();
    expect(opsChunk).toBeDefined();
    const indexContent = fs.readFileSync(path.join(DIST_ASSETS, indexChunk!), "utf8");
    expect(indexContent).not.toContain("Publish Official Coastal Advisory");
    expect(indexContent).not.toContain("/api/admin/overview");
  });
});
