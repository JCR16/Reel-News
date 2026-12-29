(() => {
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

    backdrop.addEventListener("click", event => {
        event.stopPropagation();
        const current = activePopup;
        if (!current) return;
        current.onDismiss();
    });

    window.PopupBackdrop = { show, hide };
})();
