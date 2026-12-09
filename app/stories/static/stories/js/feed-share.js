/*
 * Source Attribution
 * Reel News team: Copies story links to the clipboard and reports the result.
 */

document.querySelectorAll(".article-share").forEach((share) => {
    const button = share.querySelector(".share-button");
    const status = share.querySelector(".article-share-status");
    let statusTimeout;

    button.addEventListener("click", async () => {
        window.clearTimeout(statusTimeout);
        status.textContent = "";

        try {
            const storyUrl = new URL(button.dataset.shareUrl, window.location.origin);
            await navigator.clipboard.writeText(storyUrl.href);
            status.textContent = "Link copied";
        } catch {
            status.textContent = "Couldn’t copy link";
        }

        statusTimeout = window.setTimeout(() => {
            status.textContent = "";
        }, 2500);
    });
});
