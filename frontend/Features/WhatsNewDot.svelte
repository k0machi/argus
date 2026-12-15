<script lang="ts">
    import { featureState } from "../Stores/FeatureStore.svelte";
    import { features } from "./manifest";

    const unseen = $derived(features.filter((feature) => featureState.isUnseen(feature)).length);

    $effect(() => {
        featureState.load();
    });
</script>

{#if unseen > 0}
    <span class="whats-new-dot bg-danger rounded-circle" title="{unseen} new {unseen === 1 ? 'feature' : 'features'}">
        <span class="visually-hidden">{unseen} new {unseen === 1 ? "feature" : "features"}</span>
    </span>
{/if}

<style>
    .whats-new-dot {
        display: block;
        width: 0.5rem;
        height: 0.5rem;
        transform: translate(0.6rem, -0.1rem);
    }
</style>
