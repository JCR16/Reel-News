/*
 * Source Attribution
 * Reel News team: Controls the story preview and expanded summary.
 */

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

function setSummaryExpanded(summary, isExpanded, animate = true) {
    const { element, content, toggle } = summary;
    const startHeight = element.getBoundingClientRect().height;
    summary.expansion?.cancel();

    content.textContent = summary.preview;

    if (isExpanded) {
        const marker = document.createElement("span");
        const markerLabel = "Summary preview ended here.";
        marker.className = "summary-continuation-marker";
        marker.textContent = "◆";
        marker.title = markerLabel;
        marker.setAttribute("role", "img");
        marker.setAttribute("aria-label", markerLabel);
        const continuation = summary.fullText.slice(summary.preview.length);
        const [highlightedPrefix, spacing, words] = continuation.match(/^(\s*)(\S+(?:\s+\S+){0,3})/);
        const highlight = document.createElement("span");
        highlight.className = "summary-continuation-highlight";
        highlight.textContent = words;
        content.append("\u00a0", marker, spacing, highlight, continuation.slice(highlightedPrefix.length));
    }

    toggle.textContent = isExpanded ? "<-" : "...";
    toggle.setAttribute("aria-expanded", String(isExpanded));
    toggle.setAttribute(
        "aria-label",
        isExpanded ? "Show less of summary" : "Show full summary"
    );
    fitSummary(summary, isExpanded);

    if (animate && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        const endHeight = element.getBoundingClientRect().height;

        summary.expansion = element.animate(
            [
                { height: `${startHeight}px`, overflow: "hidden" },
                { height: `${endHeight}px`, overflow: "hidden" }
            ],
            { duration: 240, easing: isExpanded ? "ease-out" : "ease-in-out" }
        );
    }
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
            setSummaryExpanded(summary, false, false);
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
            summary.expansion?.cancel();
            fitSummary(summary, true);
        }
    });
});
