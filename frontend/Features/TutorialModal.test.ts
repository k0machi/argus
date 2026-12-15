import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup, fireEvent, waitFor } from "@testing-library/svelte";
import TutorialModal from "./TutorialModal.svelte";
import { featureState } from "../Stores/FeatureStore.svelte";
import { postedBody, primeFeatureState } from "./testing";
import type { Feature } from "./manifest";

vi.hoisted(() => {
    Object.assign(globalThis, { gArgusCurrentUser: {} });
});

const FEATURE: Feature = {
    id: "demo-feature",
    title: "A demo feature",
    released: "2026-12-01",
    summary: "Summary",
    demo: { url: "https://example.com/demo", label: "Watch the demo" },
    steps: [
        { title: "Open it", text: "Click **here**.", media: { kind: "image", url: "https://example.com/a.png", alt: "The button" } },
        { title: "Watch it", text: "A clip.", media: { kind: "video", url: "https://example.com/b.webm", alt: "The clip" } },
        { title: "Embed it", text: "A player.", media: { kind: "embed", url: "https://example.com/embed", alt: "The player" } },
    ],
};

afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    document.body.replaceChildren();
});

const renderTutorial = () => {
    const onclose = vi.fn();
    render(TutorialModal, { props: { feature: FEATURE, onclose } });
    return onclose;
};

describe("TutorialModal", () => {
    it("pages through the steps and renders each media kind", async () => {
        await primeFeatureState();
        renderTutorial();

        expect(screen.getByRole("heading", { name: "Open it" })).toBeTruthy();
        expect(screen.getByText("Step 1 of 3")).toBeTruthy();
        expect(screen.getByRole("img", { name: "The button" }).getAttribute("src")).toBe("https://example.com/a.png");
        expect((screen.getByRole("button", { name: "Back" }) as HTMLButtonElement).disabled).toBe(true);

        await fireEvent.click(screen.getByRole("button", { name: "Next" }));
        expect(screen.getByText("Step 2 of 3")).toBeTruthy();
        expect(screen.getByLabelText("The clip").tagName).toBe("VIDEO");

        await fireEvent.click(screen.getByRole("button", { name: "Next" }));
        expect(screen.getByTitle("The player").tagName).toBe("IFRAME");
        expect(screen.queryByRole("button", { name: "Next" })).toBeNull();

        await fireEvent.click(screen.getByRole("button", { name: "Back" }));
        expect(screen.getByText("Step 2 of 3")).toBeTruthy();
    });

    it("links the demo recording", async () => {
        await primeFeatureState();
        renderTutorial();
        expect(screen.getByRole("link", { name: /Watch the demo/ }).getAttribute("href")).toBe("https://example.com/demo");
    });

    it("marks the feature learned when Done closes it", async () => {
        const fetchMock = await primeFeatureState();
        const onclose = renderTutorial();

        await fireEvent.click(screen.getByRole("button", { name: "Next" }));
        await fireEvent.click(screen.getByRole("button", { name: "Next" }));
        await fireEvent.click(screen.getByRole("button", { name: "Done" }));

        expect(onclose).toHaveBeenCalledOnce();
        expect(featureState.learned.has("demo-feature")).toBe(true);
        await waitFor(() =>
            expect(postedBody(fetchMock, "/api/v1/user/features/learned")).toEqual({ feature_ids: ["demo-feature"] }),
        );
    });

    it("marks the feature learned when the close button closes it on step one", async () => {
        const fetchMock = await primeFeatureState();
        const onclose = renderTutorial();

        await fireEvent.click(screen.getByRole("button", { name: "Close" }));

        expect(onclose).toHaveBeenCalledOnce();
        await waitFor(() =>
            expect(postedBody(fetchMock, "/api/v1/user/features/learned")).toEqual({ feature_ids: ["demo-feature"] }),
        );
    });

    it("turns tutorials off from its switch", async () => {
        const fetchMock = await primeFeatureState();
        renderTutorial();

        await fireEvent.click(screen.getByRole("switch", { name: "Don't mark new features" }));

        expect(featureState.showTutorials).toBe(false);
        await waitFor(() =>
            expect(postedBody(fetchMock, "/api/v1/user/preferences")).toEqual({ key: "show_tutorials", value: false }),
        );
    });
});
