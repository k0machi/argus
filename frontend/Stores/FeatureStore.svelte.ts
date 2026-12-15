import { SvelteSet } from "svelte/reactivity";
import { isHintActive, type Feature } from "../Features/manifest";

interface LearnedFeature {
    feature_id: string;
    learned_at: string;
}

interface FeatureStateResponse {
    show_tutorials: boolean;
    learned: LearnedFeature[];
}

const postJson = (url: string, payload: object) =>
    fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });

export class FeatureState {
    loaded = $state(false);
    showTutorials = $state(false);
    readonly learned = new SvelteSet<string>();
    #loading: Promise<void> | undefined;
    #preferenceChanged = false;

    load(): Promise<void> {
        this.#loading ??= this.#fetchState();
        return this.#loading;
    }

    isUnseen(feature: Feature, now: Date = new Date()): boolean {
        return this.loaded && this.showTutorials && !this.learned.has(feature.id) && isHintActive(feature, now);
    }

    async markLearned(featureIds: string[]): Promise<void> {
        const unseen = featureIds.filter((id) => !this.learned.has(id));
        if (unseen.length === 0) return;
        for (const id of unseen) this.learned.add(id);
        try {
            const body = await (await postJson("/api/v1/user/features/learned", { feature_ids: unseen })).json();
            if (body.status !== "ok") console.warn("Argus did not record the learned features", body.response);
        } catch (error) {
            console.warn("Argus did not record the learned features", error);
        }
    }

    async setShowTutorials(value: boolean): Promise<void> {
        this.#preferenceChanged = true;
        this.showTutorials = value;
        try {
            const body = await (await postJson("/api/v1/user/preferences", { key: "show_tutorials", value })).json();
            if (body.status !== "ok") console.warn("Argus did not save the tutorials preference", body.response);
        } catch (error) {
            console.warn("Argus did not save the tutorials preference", error);
        }
    }

    async #fetchState(): Promise<void> {
        try {
            const body = await (await fetch("/api/v1/user/features")).json();
            if (body.status !== "ok") {
                console.warn("The feature state is not available", body.response);
                return;
            }
            const state: FeatureStateResponse = body.response;
            if (!this.#preferenceChanged) this.showTutorials = state.show_tutorials;
            for (const item of state.learned) this.learned.add(item.feature_id);
            this.loaded = true;
        } catch (error) {
            console.warn("The feature state is not available", error);
        }
    }
}

export const featureState = new FeatureState();
