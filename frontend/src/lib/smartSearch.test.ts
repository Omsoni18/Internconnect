import { describe, expect, it } from "vitest";
import { describeSmartQuery, looksLikeSmartQuery, parseSmartQuery, smartQueryParams } from "./smartSearch";

const CATS = [{ slug: "pharmacy", name: "Pharmacy" }, { slug: "marketing", name: "Marketing & Sales" }, { slug: "cs", name: "Computer Science" }];

describe("smart search", () => {
  it("spots requests for internships or jobs", () => {
    expect(looksLikeSmartQuery("python internships near me")).toBe(true);
    expect(looksLikeSmartQuery("Infosys")).toBe(false);
    expect(looksLikeSmartQuery("internships")).toBe(false);
  });

  it("reads skill, distance and near me", () => {
    const s = parseSmartQuery("Find Python internships within 10 km.", CATS);
    expect(s).toMatchObject({ kind: "internship", q: "python", distance: 10, nearMe: true, place: "" });
    expect(smartQueryParams(s)).toEqual({ q: "python", distance: "10" });
  });

  it("reads paid, field and city", () => {
    const s = parseSmartQuery("Find paid pharmacy internships in Vadodara", CATS);
    expect(s).toMatchObject({ kind: "internship", paid: "paid", category: "pharmacy", place: "Vadodara", placeMode: "in", q: "", nearMe: false });
    expect(describeSmartQuery(s)).toBe("Paid internships · Pharmacy · in Vadodara");
  });

  it("reads jobs for freshers near me, with the first word of a field name", () => {
    const s = parseSmartQuery("Find marketing jobs for freshers near me", CATS);
    expect(s).toMatchObject({ kind: "job", experience: "fresher", category: "marketing", nearMe: true, q: "" });
  });

  it("does not treat 'show me' as near me, and keeps multi-word places", () => {
    const s = parseSmartQuery("show me remote data analyst internships near Navi Mumbai", CATS);
    expect(s).toMatchObject({ nearMe: false, place: "Navi Mumbai", placeMode: "near", workMode: ["remote"], q: "data analyst" });
  });

  it("snaps distances to the search page's choices", () => {
    expect(parseSmartQuery("jobs within 15 km of Pune").distance).toBe(25);
    expect(parseSmartQuery("jobs within 15 km of Pune")).toMatchObject({ place: "Pune", placeMode: "near" });
  });

  it("startups", () => {
    const s = parseSmartQuery("Show startups offering internships in Gujarat", CATS);
    expect(s).toMatchObject({ startup: true, place: "Gujarat", q: "" });
    expect(smartQueryParams(s)).toEqual({ q: "startup" });
  });
});
