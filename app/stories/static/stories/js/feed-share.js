/*
 * Source Attribution
 * Reel News team: Copies story links to the clipboard and reports the result.
 */

document.querySelectorAll(".article-share").forEach((share) => {
    const button = share.querySelector(".share-button");
    const status = share.querySelector(".article-share-status");
    const storyFeed = share.closest(".feed");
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

        let message;
        try {
            const storyUrl = new URL(button.dataset.shareUrl, window.location.origin);
            await navigator.clipboard.writeText(storyUrl.href);
            message = "Link copied";
        } catch {
            message = "Couldn’t copy link";
        }

        // Ignore clipboard results that arrive after leaving the card.
        if (currentRequest === request) {
            status.textContent = message;
            statusTimeout = window.setTimeout(clearStatus, 2500);
        }
    });
});
