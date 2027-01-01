(() => {
    // A click can target the common ancestor of the press and release.
    // Check both endpoints without interfering with selection or pointer capture.
    function trackBackdrop(isBackdrop, root = document) {
        let pressed = null;
        let released = false;
        root.addEventListener("pointerdown", event => {
            released = false;
            pressed = event.button === 0 && isBackdrop(event.target, event) ? event.pointerId : null;
        }, true);
        root.addEventListener("pointerup", event => {
            // Touch capture can retarget the release to the original press target.
            released = pressed !== null && pressed === event.pointerId &&
                isBackdrop(document.elementFromPoint(event.clientX, event.clientY), event);
            pressed = null;
        }, true);
        root.addEventListener("pointercancel", () => {
            pressed = null;
            released = false;
        }, true);
        return () => {
            const valid = released;
            released = false;
            return valid;
        };
    }

    window.trackBackdrop = trackBackdrop;
    const backdrop = document.querySelector("[data-popup-backdrop]");
    if (!backdrop) return;

    let activePopup = null;
    let firstBlurFrame = null;
    let blurActivationFrame = null;

    function cancelPendingBlur() {
        if (firstBlurFrame !== null) {
            window.cancelAnimationFrame(firstBlurFrame);
            firstBlurFrame = null;
        }
        if (blurActivationFrame !== null) {
            window.cancelAnimationFrame(blurActivationFrame);
            blurActivationFrame = null;
        }
        backdrop.classList.remove("has-blur");
    }

    function hide(popup) {
        if (!activePopup || (popup && activePopup.popup !== popup)) return;
        cancelPendingBlur();
        activePopup.layer?.classList.remove("popup-backdrop-layer");
        activePopup = null;
        backdrop.classList.remove("is-visible");
        backdrop.setAttribute("aria-hidden", "true");
        backdrop.style.setProperty("--popup-backdrop-blur", "0px");
        backdrop.style.setProperty("--popup-backdrop-dim", "0");
    }

    function show({
        popup,
        layer = popup,
        blur = 2,
        dim = 0.15,
        onDismiss,
    }) {
        if (activePopup?.popup === popup) {
            activePopup.onDismiss = onDismiss;
            return;
        }
        cancelPendingBlur();
        if (activePopup && activePopup.popup !== popup) {
            const previous = activePopup;
            previous.onDismiss({ switching: true });
            if (activePopup === previous) hide(previous.popup);
        }
        activePopup?.layer?.classList.remove("popup-backdrop-layer");
        backdrop.style.setProperty("--popup-backdrop-blur", `${blur}px`);
        backdrop.style.setProperty("--popup-backdrop-dim", String(dim));
        layer?.classList.add("popup-backdrop-layer");
        activePopup = { popup, layer, onDismiss };
        backdrop.classList.add("is-visible");
        backdrop.setAttribute("aria-hidden", "false");
        const current = activePopup;
        firstBlurFrame = window.requestAnimationFrame(() => {
            firstBlurFrame = null;
            if (activePopup !== current) return;
            blurActivationFrame = window.requestAnimationFrame(() => {
                blurActivationFrame = null;
                if (activePopup === current) backdrop.classList.add("has-blur");
            });
        });
    }

    const clickedBackdrop = trackBackdrop(target => target === backdrop, backdrop);
    backdrop.addEventListener("click", event => {
        event.stopPropagation();
        const current = activePopup;
        if (!current || !clickedBackdrop()) return;
        current.onDismiss();
    });

    window.PopupBackdrop = { show, hide };
})();
