(() => {
    // Find the elements used to manage article forms.
    const addArticleButton = document.getElementById("add-article");
    const articleContainer = document.getElementById("article-forms");
    const emptyFormTemplate = document.getElementById("empty-article-form");

    // Retrieve the URL used to check existing articles.
    const checkArticleURL = articleContainer.dataset.checkUrl;

    // Retrieve Django's CSRF token for secure POST requests.
    const csrfToken = document.querySelector(
        'input[name="csrfmiddlewaretoken"]'
    ).value;

    // Django uses TOTAL_FORMS to track how many forms were submitted.
    const totalFormsInput = document.querySelector(
        'input[name="form-TOTAL_FORMS"]'
    );

    // Check whether an article already exists in the database.
    async function checkArticle(text) {

        // Avoid unnecessary requests for empty article content.
        if (!text.trim()) {
            return { status: "empty" };
        }

        try {
            // Send the article text to our Django lookup endpoint.
            const response = await fetch(checkArticleURL, {
                method: "POST",
                headers: {
                    "X-CSRFToken": csrfToken,
                },
                body: new URLSearchParams({ text: text }),
            });

            // Check whether the request was successful.
            if (!response.ok) {
                throw new Error("Article lookup failed.");
            }

            // Return the article status, classification, and confidence.
            return await response.json();

        } catch (error) {
            console.error("Article lookup failed:", error);
            return { status: "error" };
        }
    }

    // Update the classification display for an individual article.
    function updateClassificationDisplay(articleForm, result) {

        // Retrieve the classification display elements.
        const section = articleForm.querySelector(".article-classification");
        const status = articleForm.querySelector(".classification-status");
        const details = articleForm.querySelector(".classification-details");
        const label = articleForm.querySelector(".classification-label");
        const confidence = articleForm.querySelector(".classification-confidence");

        // Retrieve the reclassification and feedback fields.
        const reclassify = articleForm.querySelector('input[name$="-reclassify"]');
        const feedback = articleForm.querySelector('textarea[name$="-bias_feedback"]');

        // Only allow reclassification for previously classified articles.
        reclassify.closest("p").hidden = result.status !== "existing";

        // Reset reclassification options when no existing rating is found.
        if (result.status !== "existing" && result.status !== "pending") {
            reclassify.checked = false;
            feedback.value = "";
        }

        // Only display feedback when reclassification is selected.
        feedback.closest("p").hidden =
            result.status !== "existing" || !reclassify.checked;

        // Hide classification details unless an existing rating is found.
        section.hidden = result.status === "empty";
        details.hidden = result.status !== "existing";

        // Display the appropriate article status.
        switch (result.status) {
            case "pending":
                status.textContent = "Checking article classification…";
                break;

            case "new":
                status.textContent = "This new article will be classified automatically.";
                break;

            case "unrated":
                status.textContent = "This unrated article will be classified automatically.";
                break;

            case "existing":
                status.textContent = "Existing article found ✓";
                label.textContent = result.label;

                // Convert confidence from a decimal to a percentage.
                confidence.textContent = result.confidence == null
                    ? "Not available"
                    : Math.round(Number(result.confidence) * 100) + "%";
                break;

            case "error":
                status.textContent = "Unable to check article classification.";
                break;

            default:
                status.textContent = "";
        }
    }

    // Display the feedback field when reclassification is selected.
    articleContainer.addEventListener("change", function (event) {

        // Only respond to changes in the reclassification checkbox.
        if (!event.target.matches('input[name$="-reclassify"]')) {
            return;
        }

        // Retrieve the corresponding article form and feedback field.
        const reclassify = event.target;
        const articleForm = reclassify.closest("fieldset");
        const feedback = articleForm.querySelector(
            'textarea[name$="-bias_feedback"]'
        );

        // Show feedback only when reclassification is selected.
        feedback.closest("p").hidden = !reclassify.checked;

        // Clear feedback if reclassification is deselected.
        if (!reclassify.checked) {
            feedback.value = "";
        }
    });

    // Each row owns its debounce and request generation, including dynamically added rows.
    function initializeArticleForm(row) {
        const text = row.querySelector('textarea[name$="-text"]');
        const paywall = row.querySelector('select[name$="-ispaywalled"]');
        const edited = row.querySelector('input[name$="-paywall_edited"]');
        const saved = row.querySelector(".paywall-saved");
        const savedLabel = row.querySelector(".paywall-saved span");
        const revert = row.querySelector(".revert-paywall");
        const change = row.querySelector(".paywall-change");
        // "unknown" is a saved value. null means there is no matched article.
        let baseline = null;
        let content = text.value.trim();
        let timer;
        let generation = 0;

        function refreshPaywall() {
            const changed = baseline !== null && paywall.value !== baseline;
            saved.hidden = revert.hidden = baseline === null;
            revert.disabled = !changed;
            change.textContent = changed ? "Unsaved paywall changes" : "";
            if (paywall.value === baseline) edited.value = "";
        }

        paywall.addEventListener("change", () => {
            edited.value = "1";
            refreshPaywall();
        });

        revert.addEventListener("click", () => {
            if (baseline === null) return;
            paywall.value = baseline;
            refreshPaywall();
        });

        function scheduleLookup() {
            clearTimeout(timer);
            const current = ++generation;
            if (!content) {
                updateClassificationDisplay(row, { status: "empty" });
                return;
            }

            updateClassificationDisplay(row, { status: "pending" });
            const submitted = content;
            timer = setTimeout(async () => {
                const result = await checkArticle(submitted);
                if (current !== generation || text.value.trim() !== submitted) return;

                updateClassificationDisplay(row, result);
                if (result.status === "existing" || result.status === "unrated") {
                    baseline = result.ispaywalled == null ? "unknown" : String(result.ispaywalled);
                    savedLabel.textContent = { true: "Yes", false: "No", unknown: "Unknown" }[baseline];
                }
                // Bound edits and choices made while waiting win over the suggestion.
                if (!edited.value) paywall.value = baseline ?? (result.status === "new" ? "false" : "unknown");
                refreshPaywall();
            }, 600);
        }

        text.addEventListener("input", () => {
            const next = text.value.trim();
            if (next === content) return;
            content = next;
            baseline = null;
            paywall.value = "unknown";
            edited.value = "";
            refreshPaywall();
            updateClassificationDisplay(row, { status: "empty" });
            scheduleLookup();
        });

        refreshPaywall();
        scheduleLookup();
    }

    // Initialize all article forms when the page loads.
    articleContainer.querySelectorAll("fieldset").forEach(
        initializeArticleForm
    );

    // Add another article form when the button is clicked.
    addArticleButton.addEventListener("click", function () {

        // Get the index for the next article.
        const formIndex = Number(totalFormsInput.value);

        // Copy Django's empty form template.
        let newFormHTML = emptyFormTemplate.innerHTML;

        // Replace Django's field placeholders with the new index.
        newFormHTML = newFormHTML.replaceAll(
            "__prefix__",
            formIndex
        );

        // Replace our heading placeholder with the article number.
        newFormHTML = newFormHTML.replaceAll(
            "__number__",
            formIndex + 1
        );

        // Insert the new article form into the page.
        articleContainer.insertAdjacentHTML(
            "beforeend",
            newFormHTML
        );

        // Tell Django that another form now exists.
        totalFormsInput.value = formIndex + 1;

        // Initialize the newly added article form.
        initializeArticleForm(articleContainer.lastElementChild);
    });
})();
