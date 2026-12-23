"use strict";

document.addEventListener("DOMContentLoaded", () => {
    const field = document.querySelector("#story_form input[name=imageurl]");
    if (!field) return;

    const preview = document.createElement("img");
    preview.className = "story-image-preview";
    preview.alt = "Story image preview";
    preview.referrerPolicy = "no-referrer";
    preview.hidden = true;
    preview.addEventListener("load", () => { preview.hidden = !preview.naturalWidth; });
    preview.addEventListener("error", () => { preview.hidden = true; });
    field.after(preview);

    let timer;
    function update(delay) {
        clearTimeout(timer);
        preview.hidden = true;
        preview.removeAttribute("src");
        const value = field.value.trim();
        if (!URL.canParse(value)) return;
        const url = new URL(value);
        if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return;
        timer = setTimeout(() => { preview.src = url.href; }, delay);
    }

    field.addEventListener("input", () => update(350));
    update(0);
});
