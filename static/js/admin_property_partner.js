(() => {
    const toggle = document.getElementById("partner-toggle");
    if (!toggle) return;

    const slug = toggle.dataset.slug || "";
    const knob = document.getElementById("partner-toggle-knob");
    const label = document.getElementById("partner-toggle-label");
    const status = document.getElementById("partner-status");
    const headerBadge = document.getElementById("partner-header-badge");
    let isPartner = toggle.dataset.isPartner === "true";

    function renderToggle() {
        toggle.setAttribute("aria-checked", isPartner ? "true" : "false");
        toggle.dataset.isPartner = isPartner ? "true" : "false";
        toggle.classList.toggle("bg-primary", isPartner);
        toggle.classList.toggle("bg-surface-container-highest", !isPartner);
        knob?.classList.toggle("translate-x-6", isPartner);
        knob?.classList.toggle("translate-x-1", !isPartner);
        if (label) label.textContent = isPartner ? "Mitra aktif" : "Bukan mitra";
        headerBadge?.classList.toggle("hidden", !isPartner);
    }

    function setStatus(message, type = "muted") {
        if (!status) return;
        status.textContent = message;
        status.className = "text-label-sm min-h-5";
        if (type === "success") status.classList.add("text-primary");
        else if (type === "error") status.classList.add("text-error");
        else status.classList.add("text-on-surface-variant");
    }

    toggle.addEventListener("click", async () => {
        const nextValue = !isPartner;
        if (!nextValue) {
            const confirmed = window.confirm(
                "Nonaktifkan property ini sebagai Mitra Bro Dewata? Status listing publik tidak akan berubah."
            );
            if (!confirmed) return;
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
    });

    renderToggle();
})();
