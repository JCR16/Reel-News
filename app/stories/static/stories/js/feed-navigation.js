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
    const bookmarkPrompt = document.getElementById("bookmark-account-prompt");

    const storyActions = document.querySelector(".feed-story-actions");
    const actionStatus = document.querySelector(".feed-action-status");
    const cards = Array.from(feed.querySelectorAll(".article-card[data-story-id]"));
    const pill = document.querySelector(".navigation-pill");
    // Keep references to the live saved states as controls move into the fieldset.
    const bookmarks = cards.map(card => card.querySelector(".bookmark-button[aria-pressed]"));
    let displayedCard = null;
    let displayedIndex = -1;
    let resumeTarget = null;
    let settleFrame;
    let feedbackTimer;

    function updateBookmarkPreview() {
        if (resumeTarget) {
            // Ignore intermediate stories. Reveal the destination as it crosses the pill.
            const target = resumeTarget.card.getBoundingClientRect();
            const bounds = pill.getBoundingClientRect();
            const overlap = Math.min(target.bottom, bounds.bottom) - Math.max(target.top, bounds.top);
            const progress = Math.max(0, Math.min(1, overlap / bounds.height));
            storyActions.style.setProperty("--resume-progress", progress);
            if (bookmarks[displayedIndex]) {
                const from = Number(bookmarks[displayedIndex].getAttribute("aria-pressed") === "true");
                const to = Number(resumeTarget.bookmark.getAttribute("aria-pressed") === "true");
                storyActions.style.setProperty("--bookmark-preview", from + (to - from) * progress);
            }
            return;
        }

        if (!bookmarks[0]) {
            return;
        }

        const viewport = feed.getBoundingClientRect();
        const bounds = pill.getBoundingClientRect();
        const padding = Math.min(bounds.height / 2, Math.max(0, viewport.bottom - bounds.bottom));
        const index = Math.floor(feed.scrollTop / cards[0].getBoundingClientRect().height);
        const upper = Math.max(0, Math.min(index, cards.length - 1));
        const lower = Math.min(upper + 1, cards.length - 1);
        const boundary = cards[upper].getBoundingClientRect().bottom;
        const center = (bounds.top + bounds.bottom) / 2;
        let halfRange = bounds.height / 2 + padding;
        // On the way back, start revealing the previous story before the final
        // snap frames. Anchor to the settled card so reversing retraces the fade.
        if (upper < displayedIndex && boundary < center) {
            halfRange += bounds.height;
        }
        const distance = 0.5 + (center - boundary) / (2 * halfRange);
        const t = Math.max(0, Math.min(1, distance));
        // Blend linear and smoothstep easing to soften the ends without rushing the middle.
        const progress = (t + t * t * (3 - 2 * t)) / 2;
        const from = Number(bookmarks[upper].getAttribute("aria-pressed") === "true");
        const to = Number(bookmarks[lower].getAttribute("aria-pressed") === "true");
        storyActions.style.setProperty("--bookmark-preview", from + (to - from) * progress);
    }

    function isSnapped(card) {
        return card && Math.abs(getCardTop(card) - feed.scrollTop) <= 1;
    }

    function lockStoryActions() {
        // The fieldset lock is independent of each bookmark's request state.
        if (!storyActions.disabled) {
            storyActions.disabled = true;
            feedbackTimer = window.setTimeout(() => {
                actionStatus.textContent = "Bookmark and share will be available when the story settles.";
            }, 2000);
        }
    }

    function settleStoryActions(event) {
        window.cancelAnimationFrame(settleFrame);
        const card = cards.find(isSnapped);
        if (!card) {
            return;
        }
        // Only a completed scroll can settle an interrupted resume on another card.
        if (resumeTarget && card !== resumeTarget.card && event?.type !== "scrollend" && "onscrollend" in feed) {
            return;
        }

        // Move the story's own controls, preserving saved state and pending requests.
        if (card !== displayedCard) {
            const controls = card.querySelector(".article-card-controls");
            displayedCard?.append(storyActions.firstElementChild);
            storyActions.append(controls);
            displayedCard = card;
            displayedIndex = cards.indexOf(card);
        }
        resumeTarget = null;
        storyActions.style.removeProperty("--resume-progress");
        storyActions.disabled = false;
        storyActions.style.removeProperty("--bookmark-preview");
        window.clearTimeout(feedbackTimer);
        actionStatus.textContent = "";
    }

    // Guard activation even before a queued scroll event reaches the main thread.
    storyActions.addEventListener("click", (event) => {
        if (storyActions.disabled || !isSnapped(displayedCard)) {
            event.preventDefault();
            event.stopPropagation();
        }
    }, true);

    feed.addEventListener("scrollsnapchange", settleStoryActions);
    feed.addEventListener("scrollend", settleStoryActions);
    settleStoryActions();

    document.getElementById("refresh-feed")?.addEventListener("click", () => {
        window.location.reload();
    });

    // Retrieve the resume reading prompt and its buttons.
    const resumePrompt = document.getElementById("resume-reading-prompt");
    const resumeButton = document.getElementById("resume-reading");
    const dismissButton = document.getElementById("dismiss-resume-reading");

    // Temporarily retain the position from before the refresh.
    let resumePosition = null;
    let resumePromptTimer;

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
        resumePromptTimer = window.setTimeout(hideResumePrompt, 15_000);
    }

    // Hide the resume reading prompt and discard its saved position.
    function hideResumePrompt() {
        window.clearTimeout(resumePromptTimer);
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
            const target = findStoryCard(resumePosition.storyId);
            if (target && !isSnapped(target)) {
                resumeTarget = { card: target, bookmark: bookmarks[cards.indexOf(target)] };
                lockStoryActions();
                storyActions.style.setProperty("--resume-progress", "0");
                restoreStoryPosition(
                    resumePosition,
                    prefersReducedMotion ? "instant" : "smooth"
                );
            }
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
        updateBookmarkPreview();
        lockStoryActions();

        // If native snap events are delayed or unavailable, require a quiet
        // frame and a card aligned with the feed before unlocking.
        window.cancelAnimationFrame(settleFrame);
        settleFrame = window.requestAnimationFrame(() => {
            settleFrame = window.requestAnimationFrame(settleStoryActions);
        });

        if (bookmarkPrompt?.matches(":popover-open")) {
            bookmarkPrompt.hidePopover();
        }

        // Only check while the resume prompt is active.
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
        cards.forEach((card) => readingObserver.observe(card));
    }

    // Initialize whenever the feed page is displayed.
    window.addEventListener("pageshow", initializeFeedNavigation);
}
