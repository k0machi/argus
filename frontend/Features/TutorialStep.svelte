<script lang="ts">
    import { renderMarkdown } from "../Common/markdown";
    import type { TutorialStep } from "./manifest";

    let { step }: { step: TutorialStep } = $props();

    const html = $derived(renderMarkdown(step.text));
</script>

<h3 class="h6">{step.title}</h3>
<div class="tutorial-text">{@html html}</div>
{#if step.media?.kind === "image"}
    <img class="img-fluid rounded border" src={step.media.url} alt={step.media.alt} loading="lazy" />
{:else if step.media?.kind === "video"}
    <video class="w-100 rounded border" src={step.media.url} controls preload="metadata" aria-label={step.media.alt}>
        <a href={step.media.url} target="_blank" rel="noopener noreferrer">{step.media.alt}</a>
    </video>
{:else if step.media?.kind === "embed"}
    <div class="ratio ratio-16x9">
        <iframe
            class="rounded border"
            src={step.media.url}
            title={step.media.alt}
            loading="lazy"
            allow="fullscreen; picture-in-picture"
            referrerpolicy="strict-origin-when-cross-origin"
        ></iframe>
    </div>
{/if}

<style>
    .tutorial-text :global(p:last-child) {
        margin-bottom: 0.5rem;
    }
</style>
