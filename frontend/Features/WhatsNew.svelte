<script lang="ts">
    import { renderMarkdown } from "../Common/markdown";
    import { featureState } from "../Stores/FeatureStore.svelte";
    import TutorialModal from "./TutorialModal.svelte";
    import { features, type Feature } from "./manifest";

    const entries = features.map((feature) => ({ feature, summary: renderMarkdown(feature.summary) }));
    const formatDate = (released: string) =>
        new Date(`${released}T00:00:00Z`).toLocaleDateString(undefined, { dateStyle: "long", timeZone: "UTC" });

    const scrollIfTargeted = (node: HTMLElement, id: string) => {
        if (window.location.hash === `#${id}`) node.scrollIntoView();
    };

    let shown: Feature | null = $state(null);
    const anyUnseen = $derived(features.some((feature) => featureState.isUnseen(feature)));

    $effect(() => {
        featureState.load();
    });
</script>

<div class="border rounded bg-white shadow-sm p-2 p-md-3 d-flex flex-column gap-2 gap-md-3">
    <div class="d-flex align-items-center flex-wrap gap-2">
        <h1 class="h4 mb-0">What's new in Argus</h1>
        {#if anyUnseen}
            <button
                type="button"
                class="btn btn-sm btn-outline-secondary ms-auto"
                onclick={() =>
                    featureState.markLearned(features.filter((feature) => featureState.isUnseen(feature)).map((feature) => feature.id))}
            >
                Mark all as seen
            </button>
        {/if}
    </div>
    <div class="rounded bg-light-one p-1 p-md-2 d-flex flex-column gap-1 gap-md-2">
        {#each entries as { feature, summary } (feature.id)}
            <article
                class="bg-white rounded shadow-sm p-2 p-md-3"
                id={feature.id}
                aria-labelledby="{feature.id}-title"
                use:scrollIfTargeted={feature.id}
            >
                <div class="d-flex flex-wrap align-items-baseline gap-2">
                    <h2 class="h5 mb-1" id="{feature.id}-title">{feature.title}</h2>
                    {#if featureState.isUnseen(feature)}
                        <span class="badge bg-warning text-dark">New</span>
                    {/if}
                    <time class="text-muted small ms-auto" datetime={feature.released}>{formatDate(feature.released)}</time>
                </div>
                <div>{@html summary}</div>
                <div class="d-flex flex-wrap gap-2">
                    <button type="button" class="btn btn-sm btn-primary" onclick={() => (shown = feature)}>
                        Show tutorial
                    </button>
                    {#if feature.demo}
                        <a class="btn btn-sm btn-outline-primary" href={feature.demo.url} target="_blank" rel="noopener noreferrer">
                            <i class="fas fa-play-circle" aria-hidden="true"></i> {feature.demo.label}
                        </a>
                    {/if}
                </div>
            </article>
        {:else}
            <p class="mb-0 p-2 text-muted">Nothing announced yet.</p>
        {/each}
    </div>
</div>
{#if shown}
    <TutorialModal feature={shown} onclose={() => (shown = null)} />
{/if}
