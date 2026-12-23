"use strict";

document.addEventListener("DOMContentLoaded", () => {
    const logo = document.querySelector("[data-logo-lookup]");
    if (!logo) return;
    const {landingpage: page, csrfmiddlewaretoken: csrf} = logo.form.elements;
    if (!page || !csrf || logo.disabled || page.disabled) return;

    const controls = document.createElement("span");
    controls.className = "publisher-logo-controls";
    const preview = document.createElement("img");
    preview.className = "publisher-logo-preview";
    preview.alt = "Publisher logo preview";
    preview.referrerPolicy = "no-referrer";
    preview.hidden = true;
    preview.addEventListener("load", () => { preview.hidden = !preview.naturalWidth; });
    preview.addEventListener("error", () => { preview.hidden = true; });
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button";
    const status = document.createElement("span");
    status.setAttribute("role", "status");
    controls.append(preview, button, status);
    logo.after(controls);

    let previewTimer;
    function updatePreview(delay = 0) {
        clearTimeout(previewTimer);
        preview.hidden = true;
        preview.removeAttribute("src");
        const value = logo.value.trim();
        if (!URL.canParse(value)) return;
        const url = new URL(value);
        if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return;
        if (delay) {
            previewTimer = setTimeout(() => { preview.src = url.href; }, delay);
        } else {
            preview.src = url.href;
        }
    }

    let busy = false;
    let edits = 0;
    function refresh() {
        button.disabled = busy || !page.value.trim() || Boolean(logo.value.trim());
        button.textContent = busy ? "Finding…" : "Find logo";
    }

    function edited() {
        edits++;
        status.textContent = "";
        refresh();
    }
    page.addEventListener("input", edited);
    logo.addEventListener("input", edited);
    logo.addEventListener("input", () => updatePreview(350));
    updatePreview();
    refresh();

    button.addEventListener("click", async () => {
        if (busy || !page.value.trim() || logo.value.trim()) return;
        const start = edits;
        const landingpage = page.value;
        const original = logo.value;
        busy = true;
        status.textContent = "";
        refresh();
        try {
            const response = await fetch(logo.dataset.logoLookup, {
                method: "POST",
                mode: "same-origin",
                redirect: "error",
                headers: {"X-CSRFToken": csrf.value},
                body: new URLSearchParams({landingpage}),
            });
            const result = await response.json();
            if (start !== edits || page.value !== landingpage || logo.value !== original) {
                status.textContent = "Fields changed. Result discarded.";
            } else if (response.ok && result.url) {
                logo.value = result.url;
                updatePreview();
                status.textContent = "Logo found. Save to keep it.";
            } else {
                status.textContent = result.error || "Logo lookup failed.";
            }
        } catch {
            status.textContent = "Logo lookup failed. Please try again.";
        } finally {
            busy = false;
            refresh();
        }
    });
});
