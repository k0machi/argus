import { describe, it, expect } from "vitest";
import { features, featureById, isHintActive, sortNewestFirst, type Feature } from "./manifest";

const SLUG = /^[a-z0-9][a-z0-9-]{0,63}$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

const isHttps = (url: string) => new URL(url).protocol === "https:";

const feature = (id: string, released: string): Feature => ({ id, title: id, released, summary: "", steps: [] });

describe("feature manifest", () => {
    it("gives every feature a unique slug id", () => {
        const ids = features.map((f) => f.id);
        expect(new Set(ids).size).toBe(ids.length);
        for (const id of ids) expect(id).toMatch(SLUG);
    });

    it.each(features.map((f) => [f.id, f]))("%s has a valid release date, a title, a summary and steps", (_, f) => {
        expect(f.released).toMatch(ISO_DATE);
        expect(Number.isNaN(new Date(`${f.released}T00:00:00Z`).getTime())).toBe(false);
        expect(f.title.trim()).not.toBe("");
        expect(f.summary.trim()).not.toBe("");
        expect(f.steps.length).toBeGreaterThan(0);
        for (const step of f.steps) {
            expect(step.title.trim()).not.toBe("");
            expect(step.text.trim()).not.toBe("");
        }
    });

    it.each(features.map((f) => [f.id, f]))("%s links only https media and demos", (_, f) => {
        if (f.demo) {
            expect(isHttps(f.demo.url)).toBe(true);
            expect(f.demo.label.trim()).not.toBe("");
        }
        for (const step of f.steps) {
            if (!step.media) continue;
            expect(["image", "video", "embed"]).toContain(step.media.kind);
            expect(isHttps(step.media.url)).toBe(true);
            expect(step.media.alt.trim()).not.toBe("");
        }
    });
});

describe("manifest helpers", () => {
    it("sorts features newest first", () => {
        const sorted = sortNewestFirst([feature("old", "2026-01-01"), feature("new", "2026-06-01")]);
        expect(sorted.map((f) => f.id)).toEqual(["new", "old"]);
    });

    it("finds a feature by id", () => {
        expect(featureById(features[0].id)).toBe(features[0]);
        expect(featureById("no-such-feature")).toBeUndefined();
    });

    it("keeps a hint active for 60 days after the release", () => {
        const f = feature("f", "2026-01-01");
        expect(isHintActive(f, new Date("2026-03-01T23:59:59Z"))).toBe(true);
        expect(isHintActive(f, new Date("2026-03-02T00:00:00Z"))).toBe(false);
    });
});
