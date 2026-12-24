/*
 * Source Attribution
 * Reel News team: Copies story and original source links and reports the result.
 */

function bindLinkCopy(button, status, getUrl, { success, failure, duration, storyFeed }) {
    let statusTimeout;
    let request = 0;

    function clearStatus() {
        request++;
        window.clearTimeout(statusTimeout);
        status.textContent = "";
        storyFeed?.removeEventListener("scroll", clearStatus);
    }

    button.addEventListener("click", async () => {
        clearStatus();
        const currentRequest = request;
        storyFeed?.addEventListener("scroll", clearStatus, { passive: true });

        let copied = false;
        try {
            await navigator.clipboard.writeText(getUrl());
            copied = true;
        } catch {
            // Clipboard access may be denied or unavailable outside secure contexts.
        }

        // Ignore clipboard results that arrive after leaving the card.
        if (currentRequest === request) {
            status.classList.toggle("is-error", !copied);
            status.textContent = copied ? success : failure;
            statusTimeout = window.setTimeout(clearStatus, duration);
        }
    });
}

function bindStoryShare(share) {
    const button = share.querySelector(".share-button");
    bindLinkCopy(button, share.querySelector(".article-share-status"),
        () => new URL(button.dataset.shareUrl, window.location.origin).href,
        { success: "Link copied", failure: "Couldn’t copy link", duration: 2500, storyFeed: share.closest(".feed") });
}
document.querySelectorAll(".article-share").forEach(bindStoryShare);
document.addEventListener("saved-results", event => {
    event.target.querySelectorAll(".article-share").forEach(bindStoryShare);
});

document.querySelectorAll(".source-copy").forEach((button) => {
    const card = button.parentElement;
    bindLinkCopy(button, card.querySelector(".source-copy-status"),
        () => card.querySelector(".source-card").getAttribute("href"),
        { success: "Copied! ✓", failure: "Copy failed", duration: 2000 });
});
