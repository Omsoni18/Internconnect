import { beforeEach, describe, expect, it } from "vitest";
import { addRecent, clearRecent, loadRecent } from "./recent";

const store: Record<string, string> = {};
(globalThis as any).localStorage = {
  getItem: (k: string) => store[k] ?? null,
  setItem: (k: string, v: string) => { store[k] = v; },
  removeItem: (k: string) => { delete store[k]; },
};
const place = (name: string, lat = 22.3) => ({ name, label: "", lat, lng: 73.18, type: "city" });

describe("recent searches", () => {
  beforeEach(() => clearRecent());
  it("keeps newest first, de-duplicates and caps at 8", () => {
    let list = loadRecent();
    for (let i = 0; i < 10; i++) list = addRecent(list, place(`P${i}`, 20 + i));
    list = addRecent(list, place("P5", 25));
    expect(list.map((x) => x.name)).toEqual(["P5", "P9", "P8", "P7", "P6", "P4", "P3", "P2"]);
    expect(loadRecent()).toEqual(list);
    expect(clearRecent()).toEqual([]);
    expect(loadRecent()).toEqual([]);
  });
  it("ignores corrupted storage", () => {
    localStorage.setItem("ic-recent-map-searches", "{not json");
    expect(loadRecent()).toEqual([]);
  });
});
