import { describe, expect, it } from "vitest";
import { bytes, deviceName } from "./device.js";

describe("deviceName", () => {
  it("recunoaste browserul si sistemul", () => {
    expect(deviceName("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36")).toBe("Chrome pe Windows");
    expect(deviceName("Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0")).toBe("Edge pe Windows");
    expect(deviceName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile Safari/604.1")).toBe("Safari pe iPhone sau iPad");
    expect(deviceName("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36")).toBe("Chrome pe Android");
  });

  it("nu lasa campul gol", () => {
    expect(deviceName("")).toBe("Dispozitiv necunoscut");
  });
});

describe("bytes", () => {
  it("alege unitatea", () => {
    expect(bytes(5 * 1024 ** 2)).toBe("5 MB");
    expect(bytes(2.5 * 1024 ** 3)).toBe("2,5 GB");
  });
});
