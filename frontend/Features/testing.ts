import { vi } from "vitest";
import { featureState } from "../Stores/FeatureStore.svelte";

export interface FeatureApi {
    showTutorials?: boolean;
    learned?: string[];
}

export const stubFeatureApi = ({ showTutorials = true, learned = [] }: FeatureApi = {}) => {
    const fetchMock = vi.fn((url: string, _init?: RequestInit) => {
        const response =
            url === "/api/v1/user/features"
                ? {
                      show_tutorials: showTutorials,
                      learned: learned.map((id) => ({ feature_id: id, learned_at: "2026-12-22T10:00:00Z" })),
                  }
                : {};
        return Promise.resolve({ json: () => Promise.resolve({ status: "ok", response }) });
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
};

export const primeFeatureState = async (api: FeatureApi = {}) => {
    const fetchMock = stubFeatureApi(api);
    await featureState.load();
    featureState.loaded = true;
    featureState.showTutorials = api.showTutorials ?? true;
    featureState.learned.clear();
    for (const id of api.learned ?? []) featureState.learned.add(id);
    fetchMock.mockClear();
    return fetchMock;
};

export const postedBody = (fetchMock: ReturnType<typeof stubFeatureApi>, url: string) => {
    const call = fetchMock.mock.calls.find(([calledUrl]) => calledUrl === url);
    return call ? JSON.parse(call[1]?.body as string) : undefined;
};
