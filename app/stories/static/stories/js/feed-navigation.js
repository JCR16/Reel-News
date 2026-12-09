/*
 * Source Attribution
 * Reel News team: Preserves feed position and handles feed navigation controls.
 */

// Retrieve the scrollable feed container.
const feed = document.querySelector(".feed");

// Key used to store feed navigation information.
const feedPositionKey = "reelNews.feedPosition";

// Key used to remember the most recently viewed story.
const lastReadPositionKey = "reelNews.lastReadPosition";

const profileToggle = document.getElementById("feed-profile-toggle");
const profilePopup = document.getElementById("feed-profile-popup");

if (profileToggle && profilePopup) {
    function setProfileOpen(open) {
        profileToggle.setAttribute("aria-expanded", String(open));
        profilePopup.hidden = !open;
    }

    profileToggle.addEventListener("click", () => {
        setProfileOpen(profilePopup.hidden);
    });

    document.addEventListener("click", (event) => {
        if (!profilePopup.hidden && !profilePopup.contains(event.target) &&
            !profileToggle.contains(event.target)) {
            setProfileOpen(false);
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !profilePopup.hidden) {
            event.preventDefault();
            setProfileOpen(false);
            profileToggle.focus();
        }
    });
}

if (feed) {
    const storyActions = document.querySelector(".feed-story-actions");
    let activeStoryCard = null;

    function showStoryActions(card) {
        if (!card || card === activeStoryCard) {
            return;
        }

        const controls = card.querySelector(".article-card-controls");

        if (activeStoryCard) {
            activeStoryCard.append(storyActions.firstElementChild);
        }

        storyActions.append(controls);
        activeStoryCard = card;
    }

    showStoryActions(feed.querySelector(".article-card[data-story-id]"));

    document.getElementById("refresh-feed")?.addEventListener("click", () => {
        window.location.reload();
    });

    // Retrieve the resume reading prompt and its buttons.
    const resumePrompt = document.getElementById("resume-reading-prompt");
    const resumeButton = document.getElementById("resume-reading");
    const dismissButton = document.getElementById("dismiss-resume-reading");

    // Temporarily retain the position from before the refresh.
    let resumePosition = null;

    // Retrieve the current feed URL, including any filters or sorting.
    function getFeedUrl() {
        return window.location.pathname + window.location.search;
    }

    // Calculate a story card's position within the scrollable feed.
    function getCardTop(card) {
        return card.getBoundingClientRect().top
            - feed.getBoundingClientRect().top
            - feed.clientTop
            + feed.scrollTop;
    }

    // Capture the current position relative to a specific story.
    function getStoryPosition(card) {
        return {
            storyId: card.dataset.storyId,
            offset: feed.scrollTop - getCardTop(card),
            feedUrl: getFeedUrl()
        };
    }

    // Find a story card using its unique story ID.
    function findStoryCard(storyId) {
        return Array.from(
            feed.querySelectorAll(".article-card[data-story-id]")
        ).find((card) => card.dataset.storyId === storyId);
    }

    // Restore a previously captured story position.
    // Return whether the position was successfully restored.
    function restoreStoryPosition(position, behavior = "instant") {
        // Ensure the position belongs to the current feed configuration.
        if (!position || position.feedUrl !== getFeedUrl()) {
            return false;
        }

        // Find the previously viewed story.
        const card = findStoryCard(position.storyId);

        // The story may no longer be available in the feed.
        if (!card) {
            return false;
        }

        feed.scrollTo({
            top: getCardTop(card) + position.offset,
            behavior
        });

        return true;
    }

    // Save the feed position when a reader opens a story.
    feed.querySelectorAll(".sources-link").forEach((link) => {
        link.addEventListener("click", (event) => {
            // Ignore clicks that open a separate tab or window.
            if (event.ctrlKey || event.metaKey || event.shiftKey ||
                event.altKey || event.button !== 0) {
                return;
            }

            // Retrieve the story card associated with the link.
            const card = link.closest(".article-card");

            if (!card || !card.dataset.storyId) {
                return;
            }

            // Capture the user's current reading position.
            const position = {
                ...getStoryPosition(card),
                returnRequested: false
            };

            // Save the temporary navigation position.
            sessionStorage.setItem(
                feedPositionKey,
                JSON.stringify(position)
            );
        });
    });

    // Restore the feed position when intentionally returning from a story.
    function restoreFeedPosition(event) {
        const savedPosition = sessionStorage.getItem(feedPositionKey);

        if (!savedPosition) {
            return;
        }

        // Remove the temporary position so it cannot be reused.
        sessionStorage.removeItem(feedPositionKey);

        const position = JSON.parse(savedPosition);

        // Determine how the user arrived at the feed.
        const navigation = performance.getEntriesByType("navigation")[0];

        // Detect browser history navigation, including cached pages.
        const isHistoryNavigation =
            event.persisted || navigation?.type === "back_forward";

        // Detect an intentional return using the Back to Feed link.
        const isRequestedReturn =
            position.returnRequested === true;

        // Never automatically restore a position after refreshing.
        if (!event.persisted && isPageRefresh()) {
            return;
        }

        // Ignore temporary positions during unrelated feed visits.
        if (!isHistoryNavigation && !isRequestedReturn) {
            return;
        }

        // Restore the previously captured position.
        restoreStoryPosition(position);
    }

    // Determine whether the resume reading prompt should appear.
    function prepareResumePrompt() {
        // Only offer to resume reading after a refresh.
        if (!isPageRefresh() || !resumePrompt) {
            return;
        }

        // Retrieve the reading position from before the refresh.
        const savedPosition = sessionStorage.getItem(lastReadPositionKey);

        if (!savedPosition) {
            return;
        }

        const position = JSON.parse(savedPosition);

        // Ensure the saved position belongs to the current feed.
        if (position.feedUrl !== getFeedUrl()) {
            return;
        }

        // Ensure the previously viewed story still exists.
        const card = findStoryCard(position.storyId);

        if (!card) {
            return;
        }

        // Retrieve the first valid story in the feed.
        const firstCard = feed.querySelector(".article-card[data-story-id]");

        // Do not offer to resume reading if the reader
        // was already viewing the first story.
        if (card === firstCard || getCardTop(card) + position.offset <= 1) {
            return;
        }

        // Retain the previous position for the Resume Reading button.
        resumePosition = position;

        // Display the prompt.
        resumePrompt.hidden = false;
    }

    // Hide the resume reading prompt and discard its saved position.
    function hideResumePrompt() {
        if (resumePrompt) {
            resumePrompt.hidden = true;
        }

        resumePosition = null;
    }

    // Restore the previous reading position when requested.
    resumeButton?.addEventListener("click", () => {
        if (resumePosition) {
            const prefersReducedMotion = window.matchMedia(
                "(prefers-reduced-motion: reduce)"
            ).matches;
            restoreStoryPosition(
                resumePosition,
                prefersReducedMotion ? "instant" : "smooth"
            );
        }

        hideResumePrompt();
    });

    // Dismiss the prompt without restoring the position.
    dismissButton?.addEventListener("click", () => {
        hideResumePrompt();
    });

    // Determine whether the current page was loaded by refreshing.
    function isPageRefresh() {
        const navigation = performance.getEntriesByType("navigation")[0];

        return navigation?.type === "reload";
    }

    // Dismiss the resume prompt when the user reaches the
    // third story or their previously viewed story.
    feed.addEventListener("scroll", () => {
        // Only check while the prompt is active.
        if (!resumePosition) {
            return;
        }

        // Find the story that the resume button would jump to.
        const resumeCard = findStoryCard(resumePosition.storyId);

        // Dismiss if the user has reached or passed that story.
        if (resumeCard && feed.scrollTop >= getCardTop(resumeCard) - 5) {
            hideResumePrompt();
            return;
        }

        const cards = feed.querySelectorAll(".article-card[data-story-id]");

        // Ensure the feed contains at least three stories.
        if (cards.length < 3) {
            return;
        }

        // Retrieve the position of the third story.
        const thirdStoryTop = getCardTop(cards[2]);

        // Dismiss once the user reaches the third story.
        if (feed.scrollTop >= thirdStoryTop - 5) {
            hideResumePrompt();
        }
    }, { passive: true });

    // Track the currently visible story in the feed.
    const readingObserver = new IntersectionObserver(
        (entries) => {
            entries.forEach((entry) => {
                // Only track stories that are at least 75% visible.
                if (!entry.isIntersecting || entry.intersectionRatio < 0.75) {
                    return;
                }

                // Ignore placeholder cards without a story ID.
                if (!entry.target.dataset.storyId) {
                    return;
                }

                collapseSummariesOutside(entry.target);
                showStoryActions(entry.target);

                // Capture the position of the visible story.
                const position = getStoryPosition(entry.target);

                // Save the user's reading progress for future refreshes.
                sessionStorage.setItem(
                    lastReadPositionKey,
                    JSON.stringify(position)
                );
            });
        },
        {
            root: feed,
            threshold: 0.75
        }
    );

    // Initialize feed navigation and reading progress tracking.
    function initializeFeedNavigation(event) {
        // Only prepare the resume prompt on a fresh page load,
        // not when returning to a cached feed.
        if (!event.persisted) {
            prepareResumePrompt();
        }

        // Restore the position when returning from a story.
        restoreFeedPosition(event);

        // Begin observing all valid story cards.
        feed.querySelectorAll(".article-card[data-story-id]")
            .forEach((card) => {
                readingObserver.observe(card);
            });
    }

    // Initialize whenever the feed page is displayed.
    window.addEventListener("pageshow", initializeFeedNavigation);
}
