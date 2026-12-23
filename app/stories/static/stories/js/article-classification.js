"use strict";

document.addEventListener("DOMContentLoaded", () => {
    const political = document.getElementById("id_ispolitical");
    const category = document.getElementById("id_biascategory");
    if (!political || !category) return;

    const categories = JSON.parse(category.dataset.categories);
    const {savedCategory, savedPolitical} = category.dataset;
    const unclassified = category.options[0];
    // Remember explicit choices separately from automatic clearing on context changes.
    const choices = new Map();
    if (savedCategory) choices.set(savedPolitical, savedCategory);
    if (political.value === savedPolitical && category.value !== savedCategory) {
        choices.set(savedPolitical, category.value);
    }

    function updateChoices(initial = false, selected = category.value) {
        const labels = [...(categories[political.value] || [])];
        // Keep an existing legacy selection until the editor changes classification.
        if (initial && selected && selected === savedCategory &&
                political.value === savedPolitical && !labels.includes(selected)) {
            labels.push(selected);
        }
        category.replaceChildren(unclassified, ...labels.map(label => new Option(label, label)));
        const remembered = choices.get(political.value);
        if (labels.includes(selected)) {
            category.value = selected;
        } else if (!initial && labels.includes(remembered)) {
            category.value = remembered;
        } else {
            category.value = "";
        }
    }

    updateChoices(true);
    political.addEventListener("change", () => updateChoices());
    category.addEventListener("change", () => {
        choices.set(political.value, category.value);
        updateChoices();
    });

    const justification = document.getElementById("id_biasjustification");
    if (savedPolitical !== undefined && justification) {
        const savedText = category.dataset.savedJustification.replace(/\r\n?/g, "\n");
        const revert = document.createElement("button");
        revert.type = "button";
        revert.className = "button revert-classification";
        revert.textContent = "Revert classification";
        const status = document.createElement("span");
        status.className = "classification-status";
        status.setAttribute("role", "status");
        category.after(revert, status);

        function refreshStatus() {
            const changed = political.value !== savedPolitical ||
                category.value !== savedCategory || justification.value !== savedText;
            revert.disabled = !changed;
            status.textContent = changed ? "Unsaved classification changes" : "";
        }

        revert.addEventListener("click", () => {
            choices.clear();
            if (savedCategory) choices.set(savedPolitical, savedCategory);
            political.value = savedPolitical;
            updateChoices(true, savedCategory);
            justification.value = savedText;
            refreshStatus();
        });
        political.addEventListener("change", refreshStatus);
        category.addEventListener("change", refreshStatus);
        justification.addEventListener("input", refreshStatus);
        refreshStatus();
    }

    if (savedCategory) {
        category.form.addEventListener("submit", event => {
            if (political.value === savedPolitical && category.value === savedCategory) return;
            const effect = category.value
                ? "This sets Bias source to manual and records you as the editor."
                : "This removes the saved classification and its attribution.";
            if (!window.confirm(`${effect} The AI bias score, confidence, and stale justification will be cleared. Save changes?`)) {
                event.preventDefault();
            }
        });
    }
});
