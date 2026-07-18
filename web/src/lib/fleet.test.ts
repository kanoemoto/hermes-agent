import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import {
  estimateAgentCapacity,
  fleetStatusTone,
  formatFleetBytes,
  validateAgentDraft,
} from "./fleet";

describe("fleet helpers", () => {
  it("estimates capacity from the tighter memory and disk constraints", () => {
    expect(
      estimateAgentCapacity(
        { memory_available: 3_000, disk_available: 10_000 },
        { memory_mb: 1_000, disk_reserve_mb: 2_000 },
      ),
    ).toBe(3);
  });

  it("does not report negative capacity when reserve exceeds free space", () => {
    expect(
      estimateAgentCapacity(
        { memory_available: 128, disk_available: 128 },
        { memory_mb: 1024, disk_reserve_mb: 2048 },
      ),
    ).toBe(0);
  });

  it("classifies authentication and stopped states distinctly", () => {
    expect(fleetStatusTone("running", null)).toBe("success");
    expect(fleetStatusTone("running", "Codex authentication missing")).toBe(
      "warning",
    );
    expect(fleetStatusTone("exited", null)).toBe("destructive");
  });

  it("validates required identity, token and model fields", () => {
    expect(
      validateAgentDraft({
        id: "Bad Name",
        name: "",
        telegram_token: "",
        provider: "",
        model: "",
      }),
    ).toEqual([
      "ID must use lowercase letters, digits, and hyphens",
      "Display name is required",
      "Telegram token is required",
      "Provider and model are required",
    ]);
  });

  it("formats binary byte values for the fleet cards", () => {
    expect(formatFleetBytes(1024 * 1024 * 1024)).toBe("1.0 GB");
  });

  it("exposes agent cards as keyboard-navigable links", () => {
    const source = readFileSync(
      new URL("../pages/FleetPage.tsx", import.meta.url),
      "utf8",
    );

    expect(source).toMatch(/<Link\s+to=\{`\/fleet\/\$\{agent\.id\}`\}/);
  });

  it("allows only one fleet refresh at a time", async () => {
    const fleet = await import("./fleet");

    expect(fleet).toHaveProperty("createRefreshGate");
    const gate = (
      fleet as typeof fleet & {
        createRefreshGate: () => {
          tryStart: () => (() => void) | null;
        };
      }
    ).createRefreshGate();
    const finish = gate.tryStart();

    expect(finish).not.toBeNull();
    expect(gate.tryStart()).toBeNull();
    finish?.();
    expect(gate.tryStart()).not.toBeNull();
  });
});
