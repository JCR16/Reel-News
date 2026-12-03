function getFirstSentence(text) {
    const boundaryPattern = /[.!?](?:["')\]]*)?(?=\s|$)/g;
    let boundary;

    while ((boundary = boundaryPattern.exec(text)) !== null) {
        const candidate = text
            .slice(0, boundary.index + boundary[0].length)
            .replace(/["')\]]+$/, "")
            .trimEnd();
        const isAbbreviation = /(?:^|\s)(?:(?:[A-Za-z]\.){2,}|(?:Mr|Mrs|Ms|Dr|Prof|St|vs|etc)\.)$/i
            .test(candidate);

        if (boundary[0][0] === "." && isAbbreviation) {
            continue;
        }

        return text.slice(0, boundary.index + boundary[0].length).trim();
    }

    return text;
}

function setSummaryExpanded(summary, isExpanded) {
    summary.content.textContent = isExpanded
        ? summary.fullText
        : summary.preview;
    summary.toggle.textContent = isExpanded ? "<-" : "...";
    summary.toggle.setAttribute("aria-expanded", String(isExpanded));
    summary.toggle.setAttribute(
        "aria-label",
        isExpanded ? "Show less of summary" : "Show full summary"
    );
}

function summaryPushesActionsOutsideCard(summary) {
    const card = summary.element.closest(".article-card");
    const action = card?.querySelector(".article-action");

    return action &&
        action.getBoundingClientRect().bottom >
        card.getBoundingClientRect().bottom;
}

const expandableSummaries = [];

document.querySelectorAll(".article-summary").forEach((summary) => {
    const content = summary.querySelector(".article-summary-text");
    const toggle = summary.querySelector(".summary-toggle");

    if (!content || !toggle) {
        return;
    }

    const fullText = content.textContent.trim();
    const preview = getFirstSentence(fullText);

    if (preview === fullText) {
        return;
    }

    content.textContent = preview;
    toggle.hidden = false;
    const expandableSummary = {
        element: summary,
        content,
        toggle,
        fullText,
        preview
    };
    expandableSummaries.push(expandableSummary);

    toggle.addEventListener("click", () => {
        const isExpanded = toggle.getAttribute("aria-expanded") === "true";
        setSummaryExpanded(expandableSummary, !isExpanded);
    });
});

let previousWidth = window.innerWidth;
let previousHeight = window.innerHeight;

window.addEventListener("resize", () => {
    const currentWidth = window.innerWidth;
    const currentHeight = window.innerHeight;

    if (currentWidth < previousWidth || currentHeight < previousHeight) {
        expandableSummaries.forEach((summary) => {
            if (
                summary.toggle.getAttribute("aria-expanded") === "true" &&
                summaryPushesActionsOutsideCard(summary)
            ) {
                setSummaryExpanded(summary, false);
            }
        });
    }

    previousWidth = currentWidth;
    previousHeight = currentHeight;
});
