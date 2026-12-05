document.querySelectorAll(".article-share").forEach((share) => {
    const button = share.querySelector(".share-button");
    const status = share.querySelector(".article-share-status");
    const storyLink = share.closest(".article-card").querySelector(".sources-link");
    let statusTimeout;

    button.addEventListener("click", async () => {
        window.clearTimeout(statusTimeout);
        status.textContent = "";

        try {
            await navigator.clipboard.writeText(storyLink.href);
            status.textContent = "Link copied";
        } catch {
            status.textContent = "Couldn’t copy link";
        }

        statusTimeout = window.setTimeout(() => {
            status.textContent = "";
        }, 2500);
    });
});
