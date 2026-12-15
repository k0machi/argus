import manifest from "./features.json";

export type MediaKind = "image" | "video" | "embed";

export interface FeatureMedia {
    kind: MediaKind;
    url: string;
    alt: string;
}

export interface TutorialStep {
    title: string;
    text: string;
    media?: FeatureMedia;
}

export interface Feature {
    id: string;
    title: string;
    released: string;
    summary: string;
    demo?: { url: string; label: string };
    steps: TutorialStep[];
}

export const HINT_WINDOW_DAYS = 60;

const DAY_MS = 24 * 60 * 60 * 1000;

export const releasedAt = (feature: Feature): Date => new Date(`${feature.released}T00:00:00Z`);

export const sortNewestFirst = (list: Feature[]): Feature[] =>
    [...list].sort((a, b) => releasedAt(b).getTime() - releasedAt(a).getTime());

export const features: Feature[] = sortNewestFirst(manifest.features as Feature[]);

export const featureById = (id: string): Feature | undefined => features.find((feature) => feature.id === id);

export const isHintActive = (feature: Feature, now: Date = new Date()): boolean =>
    now.getTime() < releasedAt(feature).getTime() + HINT_WINDOW_DAYS * DAY_MS;
