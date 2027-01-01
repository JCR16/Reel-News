/*
 * Source Attribution
 * Reel News team: Manages bookmark state, requests, and guest prompts.
 */

document.addEventListener("DOMContentLoaded", () => {
    // Retrieve all bookmark buttons on the page.
    const buttons = () => document.querySelectorAll(".bookmark-button[data-add-url]");
    const isSavedPage = document.querySelector(".saved-stories") !== null;

    // No bookmark functionality is needed if no buttons exist.
    if (!isSavedPage && buttons().length === 0) {
        return;
    }

    // Retrieve the CSRF token provided by the page.
    const csrfToken = document.querySelector(
        'input[name="csrfmiddlewaretoken"]'
    ).value;

    // Synchronize bookmark states when returning to a cached page.
    window.addEventListener("pageshow", async (event) => {
        // Freshly loaded pages already contain the current bookmark state.
        if (!event.persisted) {
            return;
        }

        // Refresh the bookmark state of each button.
        const bookmarkStates = await Promise.all(Array.from(buttons(), async (button) => {
            // Prevent interactions while retrieving the current state.
            button.disabled = true;

            try {
                // Retrieve the current bookmark status from Django.
                const response = await fetch(button.dataset.statusUrl, {
                    method: "GET",
                    headers: {
                        "Accept": "application/json",
                    },
                    credentials: "same-origin",
                    cache: "no-store",
                });

                // Ensure the backend successfully processed the request.
                if (!response.ok) {
                    throw new Error(`Request failed: ${response.status}`);
                }

                const data = await response.json();

                // Verify that the response contains a valid bookmark state.
                if (typeof data.bookmarked !== "boolean") {
                    throw new Error("Invalid bookmark response.");
                }

                // Synchronize the button with the confirmed backend state.
                button.setAttribute(
                    "aria-pressed",
                    String(data.bookmarked)
                );
                return data.bookmarked;

            } catch (error) {
                // Preserve the existing state if synchronization fails.
                console.error("Bookmark synchronization failed:", error);

            } finally {
                // Re-enable the button after synchronization finishes.
                button.disabled = false;
            }
        }));
        if (isSavedPage && bookmarkStates.includes(false)) {
            document.dispatchEvent(new Event("saved-bookmarks-changed"));
        }
    });

    // Attach a click handler to each bookmark button.
    function bindBookmark(button) {
        button.addEventListener("click", async () => {

            // Determine whether the story is currently bookmarked.
            const isBookmarked =
                button.getAttribute("aria-pressed") === "true";

            // Select the appropriate backend endpoint.
            const url = isBookmarked
                ? button.dataset.removeUrl
                : button.dataset.addUrl;

            // Prevent repeated clicks while the request is processing.
            button.disabled = true;

            try {
                // Send the bookmark request to Django.
                const response = await fetch(url, {
                    method: "POST",
                    headers: {
                        "X-CSRFToken": csrfToken,
                        "Accept": "application/json",
                    },
                    credentials: "same-origin",
                });

                // Ensure the backend successfully processed the request.
                if (!response.ok) {
                    throw new Error(`Request failed: ${response.status}`);
                }

                const data = await response.json();

                // Verify that the response contains a valid bookmark state.
                if (typeof data.bookmarked !== "boolean") {
                    throw new Error("Invalid bookmark response.");
                }

                // Update the button using the confirmed backend state.
                // CSS automatically updates the icon's appearance.
                button.setAttribute(
                    "aria-pressed",
                    String(data.bookmarked)
                );
                if (isSavedPage && !data.bookmarked) {
                    document.dispatchEvent(new CustomEvent("saved-bookmarks-changed", {
                        detail: { storyId: Number(button.dataset.storyId) },
                    }));
                }

            } catch (error) {
                // Preserve the previous bookmark state if the request fails.
                console.error("Bookmark request failed:", error);
                alert("Unable to update bookmark. Please try again.");

            } finally {
                // Re-enable the button regardless of the request outcome.
                button.disabled = false;
            }
        });
    }
    buttons().forEach(bindBookmark);
    if (isSavedPage) {
        document.addEventListener("saved-results", () => buttons().forEach(bindBookmark));
    }
});
