import { describe, expect, it } from "vitest";
import type { Route } from "./maps";
import { ARRIVE_M, bearing, buildTrack, offRouteLimit, progress, shouldReroute, snap, spokenPrompt } from "./navigation";

// An L-shaped route in Vadodara: ~1 km east, then ~555 m north, 10 minutes by the router's estimate.
const LAT = 22.3;
const dLng1km = 1000 / (111_320 * Math.cos((LAT * Math.PI) / 180));
const A: [number, number] = [73.18, LAT];
const B: [number, number] = [73.18 + dLng1km, LAT];
const C: [number, number] = [B[0], LAT + 0.005];
const route: Route = {
  distance_m: 1557, duration_s: 600, mode: "car",
  geometry: { type: "LineString", coordinates: [A, B, C] },
  steps: [
    { instruction: "Head east on RC Dutt Road", distance_m: 1000, duration_s: 380, type: "depart", modifier: "", location: A },
    { instruction: "Turn left onto Productivity Road", distance_m: 557, duration_s: 220, type: "turn", modifier: "left", location: B },
    { instruction: "Arrive at your destination", distance_m: 0, duration_s: 0, type: "arrive", modifier: "", location: C },
  ],
};
const track = buildTrack(route);
const at = (lng: number, lat: number) => ({ lng, lat });

describe("navigation", () => {
  it("measures the route and places each turn on it", () => {
    expect(track.total).toBeGreaterThan(1545);
    expect(track.total).toBeLessThan(1570);
    expect(track.stepAt[0]).toBeCloseTo(0, 0);
    expect(track.stepAt[1]).toBeCloseTo(1000, -1);
    expect(track.stepAt[2]).toBeCloseTo(track.total, 0);
  });

  it("snaps a GPS fix to the route and reports the next turn", () => {
    const s = snap(track, at(A[0] + dLng1km * 0.7, LAT + 0.0001)); // 700 m along, ~11 m to the side
    expect(s.offBy).toBeGreaterThan(8);
    expect(s.offBy).toBeLessThan(14);
    expect(s.along).toBeCloseTo(700, -1);
    const p = progress(track, s.along);
    expect(p.next).toBe(1);
    expect(p.toNext).toBeCloseTo(300, -1);
    expect(p.remaining_m).toBeCloseTo(track.total - 700, -1);
    expect(p.remaining_s).toBeCloseTo(600 * (track.total - 700) / track.total, 0);
    expect(p.arrived).toBe(false);
  });

  it("moves on to the arrival after the last turn, then arrives", () => {
    const afterTurn = progress(track, 1100);
    expect(afterTurn.next).toBe(2);
    expect(progress(track, track.total - ARRIVE_M + 1).arrived).toBe(true);
  });

  it("detects leaving the route only when it is real", () => {
    const far = snap(track, at(A[0] + dLng1km * 0.5, LAT + 0.002)); // ~220 m north of the road
    expect(far.offBy).toBeGreaterThan(200);
    const limit = offRouteLimit("car", 10);
    expect(limit).toBe(50);
    expect(shouldReroute(far.offBy, limit, 1, 60_000)).toBe(false); // one bad fix is not enough
    expect(shouldReroute(far.offBy, limit, 2, 60_000)).toBe(true);
    expect(shouldReroute(far.offBy, limit, 3, 5_000)).toBe(false); // just rerouted
    expect(offRouteLimit("foot", 60)).toBe(90); // poor GPS widens the limit
  });

  it("gives compass bearings and spoken prompts", () => {
    expect(bearing(at(A[0], A[1]), at(B[0], B[1]))).toBeCloseTo(90, 0);
    expect(bearing(at(B[0], B[1]), at(C[0], C[1]))).toBeCloseTo(0, 0);
    expect(spokenPrompt(route.steps[1], 312)).toBe("In 310 metres, turn left onto Productivity Road");
    expect(spokenPrompt(route.steps[1], 1540)).toBe("In 1.5 kilometres, turn left onto Productivity Road");
    expect(spokenPrompt(route.steps[2], 40)).toBe("In 40 metres, you will arrive at your destination");
  });
});
