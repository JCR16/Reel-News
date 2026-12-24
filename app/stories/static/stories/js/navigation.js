/* Reel News team: Shared navigation controls and profile menu. */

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

const savedSort = document.querySelector(".saved-sort");
if (savedSort) {
    function closeOutside(event) {
        if (!savedSort.contains(event.target)) savedSort.open = false;
    }
    document.addEventListener("click", closeOutside);
    document.addEventListener("focusin", closeOutside);
    savedSort.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && savedSort.open) {
            savedSort.open = false;
            savedSort.querySelector("summary").focus();
        }
    });
}

document.getElementById("refresh-feed")?.addEventListener("click", () => {
    window.location.reload();
});
