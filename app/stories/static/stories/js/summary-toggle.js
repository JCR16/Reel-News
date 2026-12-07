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
    fitSummary(summary, isExpanded);
}

const summaryFeed = document.querySelector(".feed");
const summaryNavigation = document.querySelector(".navigation-pill");

function fitSummary(summary, isExpanded) {
    const { element, card, action } = summary;
    element.style.fontSize = "";
    element.style.maxHeight = "";
    element.style.overflowY = "";
    element.removeAttribute("tabindex");

    if (!isExpanded || !card || !action || !summaryFeed || !summaryNavigation) {
        return;
    }

    // Reserve the space occupied by the pill when this card is snapped into place.
    const navigationSpace = summaryFeed.getBoundingClientRect().bottom
        - summaryNavigation.getBoundingClientRect().top;
    const actionLimit = card.getBoundingClientRect().bottom - navigationSpace - 8;
    const minimumFontSize = 12;
    let fontSize = parseFloat(getComputedStyle(element).fontSize);
    let actionBottom = action.getBoundingClientRect().bottom;

    while (actionBottom > actionLimit && fontSize > minimumFontSize) {
        fontSize = Math.max(minimumFontSize, fontSize - 1);
        element.style.fontSize = `${fontSize}px`;
        actionBottom = action.getBoundingClientRect().bottom;
    }

    if (actionBottom > actionLimit) {
        const summaryHeight = element.getBoundingClientRect().height;
        const availableHeight = Math.max(0, summaryHeight - (actionBottom - actionLimit));
        element.style.maxHeight = `${availableHeight}px`;
        element.style.overflowY = "auto";
        element.tabIndex = 0;
    }
}

const expandableSummaries = [];

function collapseSummariesOutside(activeCard) {
    expandableSummaries.forEach((summary) => {
        if (
            summary.toggle.getAttribute("aria-expanded") === "true" &&
            !activeCard.contains(summary.element)
        ) {
            setSummaryExpanded(summary, false);
        }
    });
}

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
    const card = summary.closest(".article-card");
    const expandableSummary = {
        element: summary,
        card,
        action: card?.querySelector(".sources-link"),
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

window.addEventListener("resize", () => {
    expandableSummaries.forEach((summary) => {
        if (summary.toggle.getAttribute("aria-expanded") === "true") {
            fitSummary(summary, true);
        }
    });
});
