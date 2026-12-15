import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/svelte";
import WhatsNew from "./WhatsNew.svelte";
import { postedBody, primeFeatureState } from "./testing";
import { features, releasedAt } from "./manifest";

vi.hoisted(() => {
    Object.assign(globalThis, { gArgusCurrentUser: {} });
});

beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(releasedAt(features[0]).getTime() + 24 * 60 * 60 * 1000));
});

afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    document.body.replaceChildren();
});

describe("WhatsNew", () => {
    it("lists every feature newest first with an anchor", async () => {
        await primeFeatureState();
        const { container } = render(WhatsNew);

        const articles = [...container.querySelectorAll("article")];
        expect(articles.map((article) => article.id)).toEqual(features.map((feature) => feature.id));
    });

    it("lists the features even when tutorials are off", async () => {
        await primeFeatureState({ showTutorials: false });
        render(WhatsNew);

        expect(screen.getByRole("heading", { name: features[0].title })).toBeTruthy();
        expect(screen.queryByRole("button", { name: "Mark all as seen" })).toBeNull();
    });

    it("opens the tutorial of a feature", async () => {
        await primeFeatureState();
        render(WhatsNew);

        await fireEvent.click(screen.getAllByRole("button", { name: "Show tutorial" })[0]);

        expect(screen.getByRole("dialog")).toBeTruthy();
    });

    it("marks every feature as seen", async () => {
        const fetchMock = await primeFeatureState();
        render(WhatsNew);

        await fireEvent.click(screen.getByRole("button", { name: "Mark all as seen" }));

        expect(postedBody(fetchMock, "/api/v1/user/features/learned")).toEqual({
            feature_ids: features.map((feature) => feature.id),
        });
        expect(screen.queryByRole("button", { name: "Mark all as seen" })).toBeNull();
    });
});
