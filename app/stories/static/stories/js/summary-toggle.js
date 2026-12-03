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

    toggle.addEventListener("click", () => {
        const isExpanded = toggle.getAttribute("aria-expanded") === "true";

        content.textContent = isExpanded ? preview : fullText;
        toggle.textContent = isExpanded ? "..." : "<-";
        toggle.setAttribute("aria-expanded", String(!isExpanded));
        toggle.setAttribute(
            "aria-label",
            isExpanded ? "Show full summary" : "Show less of summary"
        );
    });
});
