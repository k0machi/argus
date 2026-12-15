import { mount } from "svelte";
import FeatureHint from "./Features/FeatureHint.svelte";
import WhatsNewDot from "./Features/WhatsNewDot.svelte";

const dot = document.querySelector("#whatsNewDot");
if (dot) {
    mount(WhatsNewDot, { target: dot, props: {} });
}

for (const target of document.querySelectorAll("[data-feature-hint]")) {
    mount(FeatureHint, { target, props: { feature: target.dataset.featureHint } });
}
