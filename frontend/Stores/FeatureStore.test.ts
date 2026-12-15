import { describe, it, expect, vi, afterEach } from "vitest";
import { FeatureState } from "./FeatureStore.svelte";
import { postedBody, stubFeatureApi } from "../Features/testing";
import type { Feature } from "../Features/manifest";

const FEATURE: Feature = { id: "fresh", title: "Fresh", released: "2026-12-01", summary: "", steps: [] };
const WITHIN_WINDOW = new Date("2026-12-02T00:00:00Z");

afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
});

describe("FeatureState", () => {
    it("fetches the state once however often it loads", async () => {
        const fetchMock = stubFeatureApi({ learned: ["fresh"] });
        const state = new FeatureState();

        await Promise.all([state.load(), state.load()]);
        await state.load();

        expect(fetchMock).toHaveBeenCalledTimes(1);
        expect(state.loaded).toBe(true);
        expect(state.learned.has("fresh")).toBe(true);
    });

    it("counts a feature unseen only once loaded, with tutorials on, unlearned and in its window", async () => {
        stubFeatureApi();
        const state = new FeatureState();
        expect(state.isUnseen(FEATURE, WITHIN_WINDOW)).toBe(false);

        await state.load();
        expect(state.isUnseen(FEATURE, WITHIN_WINDOW)).toBe(true);
        expect(state.isUnseen(FEATURE, new Date("2027-03-01T00:00:00Z"))).toBe(false);

        state.showTutorials = false;
        expect(state.isUnseen(FEATURE, WITHIN_WINDOW)).toBe(false);
    });

    it("shows no hints when the state request fails", async () => {
        vi.spyOn(console, "warn").mockImplementation(() => {});
        vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
        const state = new FeatureState();

        await state.load();

        expect(state.loaded).toBe(false);
        expect(state.isUnseen(FEATURE, WITHIN_WINDOW)).toBe(false);
    });

    it("posts only the features not learned yet", async () => {
        const fetchMock = stubFeatureApi({ learned: ["old"] });
        const state = new FeatureState();
        await state.load();

        await state.markLearned(["old", "fresh"]);

        expect(state.learned.has("fresh")).toBe(true);
        expect(postedBody(fetchMock, "/api/v1/user/features/learned")).toEqual({ feature_ids: ["fresh"] });
    });

    it("posts nothing when every feature is learned", async () => {
        const fetchMock = stubFeatureApi({ learned: ["old"] });
        const state = new FeatureState();
        await state.load();
        fetchMock.mockClear();

        await state.markLearned(["old"]);

        expect(fetchMock).not.toHaveBeenCalled();
    });

    it("keeps a feature hidden for the page when the learned post fails", async () => {
        vi.spyOn(console, "warn").mockImplementation(() => {});
        stubFeatureApi();
        const state = new FeatureState();
        await state.load();
        vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));

        await state.markLearned(["fresh"]);

        expect(state.isUnseen(FEATURE, WITHIN_WINDOW)).toBe(false);
    });

    it("keeps a preference set while the state request is still out", async () => {
        let answer: (value: unknown) => void = () => {};
        const stateBody = { status: "ok", response: { show_tutorials: true, learned: [] } };
        vi.stubGlobal("fetch", vi.fn((url: string) =>
            url === "/api/v1/user/features"
                ? new Promise((resolve) => (answer = resolve))
                : Promise.resolve({ json: () => Promise.resolve({ status: "ok", response: {} }) }),
        ));
        const state = new FeatureState();
        const loading = state.load();

        await state.setShowTutorials(false);
        answer({ json: () => Promise.resolve(stateBody) });
        await loading;

        expect(state.showTutorials).toBe(false);
    });

    it("saves the tutorials preference", async () => {
        const fetchMock = stubFeatureApi();
        const state = new FeatureState();

        await state.setShowTutorials(false);

        expect(state.showTutorials).toBe(false);
        expect(postedBody(fetchMock, "/api/v1/user/preferences")).toEqual({ key: "show_tutorials", value: false });
    });
});
