/* Reel News team: Keep a tab-local reading position across public pages. */
const feedSession = (() => {
    const key = "reelNews.lastReadPosition";
    const returnHash = "#resume-feed";

    function read(feedPath = location.pathname) {
        try {
            const position = JSON.parse(sessionStorage.getItem(key));
            if (typeof position?.storyId !== "string" || !position.storyId ||
                typeof position.feedUrl !== "string") {
                return null;
            }
            const url = new URL(position.feedUrl, location.origin);
            if (url.origin !== location.origin || url.pathname !== feedPath ||
                url.searchParams.getAll("filter").includes("saved")) {
                return null;
            }
            return { storyId: position.storyId, feedUrl: url.pathname + url.search };
        } catch {
            return null;
        }
    }

    function save(storyId) {
        try {
            sessionStorage.setItem(key, JSON.stringify({
                storyId,
                feedUrl: location.pathname + location.search
            }));
        } catch {
            // Storage may be blocked. Navigation still works without restoration.
        }
    }

    // A fragment marks only deliberate returns, without a pending flag in other tabs.
    const links = Array.from(document.querySelectorAll("a[data-feed-return]"), link => ({
        link, defaultUrl: new URL(link.href)
    }));
    function updateLinks() {
        for (const { link, defaultUrl } of links) {
            const position = read(defaultUrl.pathname);
            link.href = position ? position.feedUrl + returnHash : defaultUrl.href;
        }
    }

    if (links.length) {
        updateLinks();
        window.addEventListener("pageshow", updateLinks);
    }

    return { read, save, returnHash };
})();
