/* Reel News team: Shared navigation controls and profile menu. */

const profileToggle = document.getElementById("feed-profile-toggle");
const profilePopup = document.getElementById("feed-profile-popup");

if (profileToggle && profilePopup) {
    const clickedOutside = window.trackBackdrop(target =>
        !profilePopup.hidden && !profilePopup.contains(target) && !profileToggle.contains(target));
    function setProfileOpen(open) {
        profileToggle.setAttribute("aria-expanded", String(open));
        profilePopup.hidden = !open;
    }

    profileToggle.addEventListener("click", () => {
        setProfileOpen(profilePopup.hidden);
    });

    document.addEventListener("click", (event) => {
        if (!profilePopup.hidden && !profilePopup.contains(event.target) &&
            !profileToggle.contains(event.target) && (!event.detail || clickedOutside())) {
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

for (const picker of document.querySelectorAll(".saved-picker")) {
    const clickedOutside = window.trackBackdrop(target => picker.open && !picker.contains(target));
    function closeOutside(event) {
        if (event.type === "click" && event.detail && !clickedOutside()) return;
        if (!picker.contains(event.target)) picker.open = false;
    }
    document.addEventListener("click", closeOutside);
    document.addEventListener("focusin", closeOutside);
    picker.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && picker.open) {
            picker.open = false;
            picker.querySelector("summary").focus();
        }
    });
}

document.getElementById("refresh-feed")?.addEventListener("click", () => {
    window.location.reload();
});
