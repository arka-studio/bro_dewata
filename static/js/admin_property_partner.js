(() => {
    const toggle = document.getElementById("partner-toggle");
    if (!toggle) return;

    const slug = toggle.dataset.slug || "";
    const knob = document.getElementById("partner-toggle-knob");
    const label = document.getElementById("partner-toggle-label");
    const status = document.getElementById("partner-status");
    const headerBadge = document.getElementById("partner-header-badge");
    const isCheckbox = toggle.matches('input[type="checkbox"]');
    let isPartner = toggle.dataset.isPartner === "true";

    function renderToggle() {
        toggle.setAttribute("aria-checked", isPartner ? "true" : "false");
        toggle.dataset.isPartner = isPartner ? "true" : "false";

        if (isCheckbox) {
            toggle.checked = isPartner;
        } else {
            toggle.classList.toggle("bg-primary", isPartner);
            toggle.classList.toggle("bg-surface-container-highest", !isPartner);
            knob?.classList.toggle("translate-x-6", isPartner);
            knob?.classList.toggle("translate-x-1", !isPartner);
        }

        if (label) {
            label.textContent = isPartner ? "Mitra aktif" : "Bukan mitra";
            label.classList.toggle("text-bg-success", isPartner);
            label.classList.toggle("text-bg-secondary", !isPartner);
        }

        if (headerBadge) {
            headerBadge.classList.toggle("d-none", !isPartner);
            headerBadge.classList.toggle("hidden", !isPartner);
        }

        window.dispatchEvent(new CustomEvent("brodewata:partner-status-changed", {
            detail: { isPartner }
        }));
    }

    function setStatus(message, type = "muted") {
        if (!status) return;
        status.textContent = message;
        status.classList.remove(
            "text-success",
            "text-danger",
            "text-muted",
            "text-primary",
            "text-error",
            "text-on-surface-variant"
        );
        if (type === "success") {
            status.classList.add("text-success", "text-primary");
        } else if (type === "error") {
            status.classList.add("text-danger", "text-error");
        } else {
            status.classList.add("text-muted", "text-on-surface-variant");
        }
    }

    async function updatePartnerStatus(nextValue) {
        if (!nextValue) {
            const confirmed = window.confirm(
                "Nonaktifkan property ini sebagai Mitra Bro Dewata? Status listing publik tidak akan berubah."
            );
            if (!confirmed) {
                renderToggle();
                return;
            }
        }

        toggle.disabled = true;
        setStatus(nextValue ? "Mengaktifkan status mitra..." : "Menonaktifkan status mitra...");

        try {
            const response = await fetch(`/api/admin/properties/${encodeURIComponent(slug)}/partner`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ is_partner: nextValue })
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) {
                throw new Error(data.detail || "Gagal memperbarui status mitra.");
            }

            isPartner = data.is_partner === true;
            renderToggle();
            setStatus(
                isPartner ? "Property aktif sebagai Mitra Bro Dewata." : "Status mitra dinonaktifkan.",
                "success"
            );
        } catch (error) {
            renderToggle();
            setStatus(error.message || "Gagal memperbarui status mitra.", "error");
            console.error(error);
        } finally {
            toggle.disabled = false;
        }
    }

    if (isCheckbox) {
        toggle.addEventListener("change", () => updatePartnerStatus(toggle.checked));
    } else {
        toggle.addEventListener("click", () => updatePartnerStatus(!isPartner));
    }

    renderToggle();
})();
