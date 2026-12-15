<script lang="ts">
    import ModalWindow from "../Common/ModalWindow.svelte";
    import { featureState } from "../Stores/FeatureStore.svelte";
    import TutorialStep from "./TutorialStep.svelte";
    import type { Feature } from "./manifest";

    let { feature, onclose }: { feature: Feature; onclose: () => void } = $props();

    let index = $state(0);
    const step = $derived(feature.steps[index]);
    const last = $derived(index === feature.steps.length - 1);

    const close = () => {
        featureState.markLearned([feature.id]);
        onclose();
    };
</script>

<ModalWindow widthClass="w-75" on:modalClose={close}>
    {#snippet title()}{feature.title}{/snippet}
    {#snippet body()}
        <TutorialStep {step} />
        <div class="d-flex flex-wrap align-items-center gap-2 border-top pt-3 mt-3">
            <span class="text-muted small" aria-live="polite">Step {index + 1} of {feature.steps.length}</span>
            {#if feature.demo}
                <a class="small" href={feature.demo.url} target="_blank" rel="noopener noreferrer">
                    <i class="fas fa-play-circle" aria-hidden="true"></i> {feature.demo.label}
                </a>
            {/if}
            <div class="form-check form-switch small mb-0 ms-md-3">
                <input
                    class="form-check-input"
                    type="checkbox"
                    role="switch"
                    id="tutorialHide-{feature.id}"
                    checked={!featureState.showTutorials}
                    onchange={(event) => featureState.setShowTutorials(!event.currentTarget.checked)}
                />
                <label class="form-check-label" for="tutorialHide-{feature.id}">Don't mark new features</label>
            </div>
            <div class="ms-auto d-flex gap-2">
                <button type="button" class="btn btn-outline-secondary" disabled={index === 0} onclick={() => (index -= 1)}>
                    Back
                </button>
                {#if last}
                    <button type="button" class="btn btn-primary" onclick={close}>Done</button>
                {:else}
                    <button type="button" class="btn btn-primary" onclick={() => (index += 1)}>Next</button>
                {/if}
            </div>
        </div>
    {/snippet}
</ModalWindow>
