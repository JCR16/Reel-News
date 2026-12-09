/*
 * Source Attribution
 * Reel News team: Restores the feed destination when returning from story details.
 */

// Retrieve the Back to Feed link.
const backToFeed = document.getElementById("back-to-feed");

// Key used to store feed navigation information.
const feedPositionKey = "reelNews.feedPosition";

if (backToFeed) {
    // Preserve the original Django-generated destination.
    const defaultFeedHref = backToFeed.href;

    // Update the Back to Feed destination when appropriate.
    function updateBackToFeedLink() {
        // Reset navigation in case the detail page was restored from cache.
        backToFeed.href = defaultFeedHref;
        backToFeed.onclick = null;

        const savedPosition = sessionStorage.getItem(feedPositionKey);

        // Keep the default feed URL if no position was saved.
        if (!savedPosition) {
            return;
        }

        try {
            const position = JSON.parse(savedPosition);

            // Ensure the saved position belongs to this story.
            if (position.storyId !== backToFeed.dataset.storyId) {
                return;
            }

            // Ensure a feed URL was saved.
            if (typeof position.feedUrl !== "string") {
                return;
            }

            // Convert the saved relative URL into a URL object.
            const feedUrl = new URL(
                position.feedUrl,
                window.location.origin
            );

            // Prevent navigation to external websites.
            if (feedUrl.origin !== window.location.origin) {
                return;
            }

            // Ensure the destination is the expected feed page.
            const defaultFeedUrl = new URL(backToFeed.href);

            if (feedUrl.pathname !== defaultFeedUrl.pathname) {
                return;
            }

            // Update the link to preserve the previous feed configuration.
            backToFeed.href = feedUrl.href;

            // Mark the return as intentional when the user clicks Back to Feed.
            backToFeed.onclick = (event) => {
                // Ignore clicks that open a separate tab or window.
                if (event.ctrlKey || event.metaKey || event.shiftKey ||
                    event.altKey || event.button !== 0) {
                    return;
                }

                // Mark the saved navigation position for restoration.
                position.returnRequested = true;

                sessionStorage.setItem(
                    feedPositionKey,
                    JSON.stringify(position)
                );
            };

        } catch (error) {
            // Keep the default destination if the saved data is invalid.
            console.warn("Unable to restore the feed URL:", error);
        }
    }

    // Update the link whenever the detail page is displayed.
    window.addEventListener("pageshow", updateBackToFeedLink);
}