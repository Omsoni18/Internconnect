import { describe, expect, it } from "vitest";
import { fmtArea, fmtLength, pathKm, polygonAreaKm2, segmentKm } from "./measure";

describe("measure", () => {
  it("measures distances", () => {
    // Mumbai CSMT to Pune station: about 120 km in a straight line.
    expect(segmentKm({ lat: 18.9401, lng: 72.8352 }, { lat: 18.5286, lng: 73.8743 })).toBeGreaterThan(115);
    expect(segmentKm({ lat: 18.9401, lng: 72.8352 }, { lat: 18.5286, lng: 73.8743 })).toBeLessThan(125);
    expect(pathKm([{ lat: 0, lng: 0 }, { lat: 0, lng: 1 }, { lat: 0, lng: 2 }])).toBeCloseTo(222.4, 0);
    expect(pathKm([{ lat: 0, lng: 0 }])).toBe(0);
  });

  it("measures areas", () => {
    // 0.01° x 0.01° square at the equator: about 1.11 km x 1.11 km = 1.24 km².
    const sq = [{ lat: 0, lng: 0 }, { lat: 0, lng: 0.01 }, { lat: 0.01, lng: 0.01 }, { lat: 0.01, lng: 0 }];
    expect(polygonAreaKm2(sq)).toBeCloseTo(1.236, 2);
    expect(polygonAreaKm2(sq.slice(0, 2))).toBe(0);
  });

  it("formats", () => {
    expect(fmtLength(0.4567)).toBe("457 m");
    expect(fmtLength(12.345)).toBe("12.3 km");
    expect(fmtArea(0.005)).toBe("5,000 m²");
    expect(fmtArea(0.5)).toBe("50.00 hectares");
    expect(fmtArea(3.456)).toBe("3.46 km²");
  });
});
