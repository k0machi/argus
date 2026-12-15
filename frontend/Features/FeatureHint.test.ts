import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/svelte";
import FeatureHint from "./FeatureHint.svelte";
import { primeFeatureState } from "./testing";
import { features, releasedAt } from "./manifest";

vi.hoisted(() => {
    Object.assign(globalThis, { gArgusCurrentUser: {} });
});

const FEATURE = features[0];
const DAY_MS = 24 * 60 * 60 * 1000;

beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(releasedAt(FEATURE).getTime() + DAY_MS));
});

afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    document.body.replaceChildren();
});

const hint = () => screen.queryByRole("button", { name: "New" });

describe("FeatureHint", () => {
    it("shows New for an unlearned feature and opens its tutorial", async () => {
        await primeFeatureState();
        render(FeatureHint, { props: { feature: FEATURE.id } });

        await fireEvent.click(hint()!);

        expect(screen.getByRole("dialog")).toBeTruthy();
        expect(screen.getByText(`Step 1 of ${FEATURE.steps.length}`)).toBeTruthy();
    });

    it("hides once the tutorial closes", async () => {
        await primeFeatureState();
        render(FeatureHint, { props: { feature: FEATURE.id } });

        await fireEvent.click(hint()!);
        await fireEvent.click(screen.getByRole("button", { name: "Close" }));

        expect(hint()).toBeNull();
        expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("stays hidden for a learned feature", async () => {
        await primeFeatureState({ learned: [FEATURE.id] });
        render(FeatureHint, { props: { feature: FEATURE.id } });
        expect(hint()).toBeNull();
    });

    it("stays hidden when tutorials are off", async () => {
        await primeFeatureState({ showTutorials: false });
        render(FeatureHint, { props: { feature: FEATURE.id } });
        expect(hint()).toBeNull();
    });

    it("stays hidden after the hint window", async () => {
        vi.setSystemTime(new Date(releasedAt(FEATURE).getTime() + 61 * DAY_MS));
        await primeFeatureState();
        render(FeatureHint, { props: { feature: FEATURE.id } });
        expect(hint()).toBeNull();
    });

    it("renders nothing for an unknown feature id", async () => {
        await primeFeatureState();
        render(FeatureHint, { props: { feature: "no-such-feature" } });
        expect(hint()).toBeNull();
    });
});
