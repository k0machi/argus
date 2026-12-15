import { mount } from "svelte";
import WhatsNew from "./Features/WhatsNew.svelte";

const target = document.querySelector("#whatsNew");
if (target) {
    mount(WhatsNew, { target, props: {} });
}
