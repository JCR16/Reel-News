/*
 * Source Attribution
 * Reel News team: Preserves feed position and handles feed navigation controls.
 */

// Retrieve the scrollable feed container.
const feed = document.querySelector(".feed");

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
        // Native fieldset locking remains independent of bookmark requests.
        // Scrolling itself should never announce a warning.
        storyActions.disabled = true;
    }

    function showBlockedAction() {
        window.clearTimeout(feedbackTimer);
        actionStatus.textContent = "Wait for the story to settle.";
        feedbackTimer = window.setTimeout(() => {
            actionStatus.textContent = "";
        }, 1500);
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
            feedSession.save(card.dataset.storyId);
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
            showBlockedAction();
        }
    }, true);

    feed.addEventListener("scrollsnapchange", settleStoryActions);
    feed.addEventListener("scrollend", settleStoryActions);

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

    function findStoryCard(storyId) {
        return cards.find(card => card.dataset.storyId === storyId);
    }

    // Always align to the current card geometry, even after a reorder or resize.
    function restoreStoryPosition(position, behavior = "instant") {
        const card = position?.feedUrl === getFeedUrl() && findStoryCard(position.storyId);
        feed.scrollTo({ top: card ? getCardTop(card) : 0, behavior });
        if (behavior === "instant") {
            settleStoryActions();
        }
    }

    // Determine whether the resume reading prompt should appear.
    function prepareResumePrompt() {
        // Only offer to resume reading after a refresh.
        if (!isPageRefresh() || !resumePrompt) {
            return;
        }

        const position = feedSession.read();
        const card = position?.feedUrl === getFeedUrl() && findStoryCard(position.storyId);
        if (!card || card === cards[0]) {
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
        // Instant restoration already bound the correct controls synchronously.
        if (!storyActions.disabled && isSnapped(displayedCard)) {
            return;
        }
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
            });
        },
        {
            root: feed,
            threshold: 0.75
        }
    );

    // Prevent browser scroll recovery from overriding the ID-based snap destination.
    history.scrollRestoration = "manual";
    const requestedReturn = location.hash === feedSession.returnHash;
    if (requestedReturn) {
        history.replaceState(history.state, "", getFeedUrl());
    }

    // Read the pre-refresh position before binding the first card and saving it.
    prepareResumePrompt();
    const fromHistory = performance.getEntriesByType("navigation")[0]?.type === "back_forward";
    restoreStoryPosition(requestedReturn || fromHistory ? feedSession.read() : null);
    cards.forEach(card => readingObserver.observe(card));

    window.addEventListener("pageshow", event => {
        if (event.persisted) {
            restoreStoryPosition(feedSession.read());
        }
    });
}
