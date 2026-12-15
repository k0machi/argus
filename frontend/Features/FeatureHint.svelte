<script lang="ts">
    import { featureState } from "../Stores/FeatureStore.svelte";
    import TutorialModal from "./TutorialModal.svelte";
    import { featureById } from "./manifest";

    let { feature: featureId }: { feature: string } = $props();

    const feature = $derived(featureById(featureId));
    let open = $state(false);

    $effect(() => {
        featureState.load();
    });
</script>

{#if feature && featureState.isUnseen(feature)}
    <button
        type="button"
        class="btn btn-sm btn-warning rounded-pill py-0 px-2 feature-hint"
        title="New: {feature.title}"
        onclick={() => (open = true)}
    >
        New
    </button>
{/if}
{#if feature && open}
    <TutorialModal {feature} onclose={() => (open = false)} />
{/if}

<style>
    .feature-hint {
        font-size: 0.75rem;
        line-height: 1.4;
    }
</style>
