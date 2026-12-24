"use strict";

document.addEventListener("DOMContentLoaded", () => {
    // Group Django's existing rows, including read-only fields and validation errors.
    const names = ["imagecredit", "imagesource", "imagesourceurl", "imagelicense"];
    const rows = names.map(name => document.querySelector(`#story_form .form-row.field-${name}`));
    if (rows.every(Boolean)) {
        const credits = document.createElement("details");
        const summary = document.createElement("summary");
        summary.className = "form-row";
        summary.textContent = "Story Image Credits";
        credits.open = rows.some(row => row.querySelector(".errors"));
        rows[0].before(credits);
        credits.append(summary, ...rows);
    }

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

    const form = field.form;
    const confirm = form.elements.confirm_attribution;
    if (!confirm) return;
    const saved = JSON.parse(field.dataset.savedImage);
    const value = name => form.elements[name].value.trim();
    const confirmation = confirm.closest(".form-row");
    const caption = document.createElement("div");
    caption.className = "form-row story-image-caption";
    caption.setAttribute("role", "status");
    const warning = document.createElement("div");
    warning.className = "form-row story-image-warning";
    warning.setAttribute("role", "status");
    confirmation.before(caption, warning);

    function attributionText(name) {
        const text = value(name);
        return text.includes("://") || /^(\/\/|www\.)/i.test(text) ? "" : text;
    }

    function refreshAttribution() {
        const image = field.value.trim();
        const credit = attributionText("imagecredit");
        const source = attributionText("imagesource");
        const license = attributionText("imagelicense");
        const page = value("imagesourceurl");
        const hasPage = /^https?:\/\//i.test(page) && URL.canParse(page);
        let text = "";
        if (credit) text = source ? `Photo by ${credit} on ${source}` : `Photo by ${credit}`;
        else if (source) text = `Image: ${source}`;
        else if (hasPage) text = "View original image";
        caption.hidden = !image || !(text || license);
        caption.textContent = text;
        if (hasPage) {
            const link = document.createElement("a");
            link.href = page;
            link.textContent = text;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            caption.replaceChildren(link);
        }
        if (license) caption.append(text ? ` · ${license}` : license);

        const changed = saved.imageurl && image !== saved.imageurl && names.some(name => saved[name]);
        const needsConfirmation = changed && image && names.every(name => value(name) === saved[name]);
        confirmation.hidden = !needsConfirmation;
        if (!needsConfirmation) confirm.checked = false;
        warning.hidden = !changed;
        if (!image) warning.textContent = "Removing this image will clear its attribution when you save.";
        else if (needsConfirmation) warning.textContent = "Image URL changed. Update or clear the previous attribution, or confirm it still applies.";
        else warning.textContent = "Image URL changed. Check the updated attribution before saving.";
    }

    field.addEventListener("input", () => {
        confirm.checked = false;
        refreshAttribution();
    });
    names.forEach(name => form.elements[name].addEventListener("input", refreshAttribution));
    refreshAttribution();
});
