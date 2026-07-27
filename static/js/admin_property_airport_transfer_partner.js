(() => {
    const card = document.getElementById("airport-transfer-partner-card");
    if (!card) return;

    const globalToggle = document.getElementById("partner-toggle");
    const enabledInput = document.getElementById("airport-transfer-enabled");
    const tierOneInput = document.getElementById("airport-transfer-tier-1");
    const tierTwoInput = document.getElementById("airport-transfer-tier-2");
    const priorityInput = document.getElementById("airport-transfer-priority");
    const saveButton = document.getElementById("save-airport-transfer-partner");
    const status = document.getElementById("airport-transfer-partner-status");
    const disabledNotice = document.getElementById("airport-transfer-disabled-notice");
    const tierOneHelp = document.getElementById("airport-transfer-tier-1-help");
    const tierTwoHelp = document.getElementById("airport-transfer-tier-2-help");
    const slug = card.dataset.slug || "";

    if (!enabledInput || !tierOneInput || !tierTwoInput || !priorityInput || !saveButton) {
        return;
    }

    let isPartner = globalToggle?.dataset.isPartner === "true";

    function selectedTier() {
        return tierTwoInput.checked ? 2 : 1;
    }

    function setStatus(message, type = "muted") {
        if (!status) return;
        status.textContent = message;
        status.classList.remove("text-success", "text-danger", "text-muted", "text-warning");
        if (type === "success") {
            status.classList.add("text-success");
        } else if (type === "error") {
            status.classList.add("text-danger");
        } else if (type === "warning") {
            status.classList.add("text-warning");
        } else {
            status.classList.add("text-muted");
        }
    }

    function applyConfig(config) {
        enabledInput.checked = config?.enabled !== false;
        tierOneInput.checked = Number(config?.tier) !== 2;
        tierTwoInput.checked = Number(config?.tier) === 2;
        priorityInput.value = String(Number(config?.priority) || 0);
    }

    function render() {
        const controls = [enabledInput, tierOneInput, tierTwoInput, priorityInput, saveButton];
        controls.forEach((control) => {
            control.disabled = !isPartner;
        });

        disabledNotice?.classList.toggle("d-none", isPartner);
        tierOneHelp?.classList.toggle("d-none", selectedTier() !== 1);
        tierTwoHelp?.classList.toggle("d-none", selectedTier() !== 2);

        if (!isPartner) {
            setStatus("Aktifkan Kemitraan Bro Dewata terlebih dahulu.", "warning");
        } else if (status?.dataset.autoMessage === "true") {
            setStatus("");
        }
    }

    async function loadSettings() {
        try {
            const response = await fetch(
                `/api/admin/properties/${encodeURIComponent(slug)}/partner/airport-transfer`,
                { headers: { "Accept": "application/json" } }
            );
            const data = await response.json().catch(() => ({}));
            if (!response.ok) {
                throw new Error(data.detail || "Gagal memuat pengaturan Airport Transfer.");
            }
            applyConfig(data.airport_transfer || {});
            render();
        } catch (error) {
            render();
            setStatus(error.message || "Gagal memuat pengaturan Airport Transfer.", "error");
            console.error(error);
        }
    }

    async function saveSettings() {
        if (!isPartner) {
            render();
            return;
        }

        const tier = selectedTier();
        const priority = Number.parseInt(priorityInput.value || "0", 10);
        if (!Number.isInteger(priority) || priority < 0 || priority > 10000) {
            setStatus("Priority harus berupa angka 0 sampai 10000.", "error");
            priorityInput.focus();
            return;
        }

        if (tier === 2 && enabledInput.checked) {
            const confirmed = window.confirm(
                "Aktifkan Tier 2 Exclusive? Pada rute yang eligible, hanya property ini yang tampil pada kategorinya."
            );
            if (!confirmed) return;
        }

        saveButton.disabled = true;
        setStatus("Menyimpan pengaturan Airport Transfer...");

        try {
            const response = await fetch(
                `/api/admin/properties/${encodeURIComponent(slug)}/partner/airport-transfer`,
                {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        enabled: enabledInput.checked,
                        tier,
                        priority
                    })
                }
            );
            const data = await response.json().catch(() => ({}));
            if (!response.ok) {
                throw new Error(data.detail || "Gagal menyimpan pengaturan Airport Transfer.");
            }

            const config = data.airport_transfer || {};
            applyConfig(config);
            render();
            setStatus(
                Number(config.tier) === 2 && config.enabled !== false
                    ? "Tier 2 Exclusive aktif untuk Airport Transfer."
                    : "Pengaturan Airport Transfer berhasil disimpan.",
                "success"
            );
        } catch (error) {
            setStatus(error.message || "Gagal menyimpan pengaturan Airport Transfer.", "error");
            console.error(error);
        } finally {
            saveButton.disabled = !isPartner;
        }
    }

    tierOneInput.addEventListener("change", render);
    tierTwoInput.addEventListener("change", render);
    saveButton.addEventListener("click", saveSettings);

    window.addEventListener("brodewata:partner-status-changed", async (event) => {
        const wasPartner = isPartner;
        isPartner = event.detail?.isPartner === true;
        if (!wasPartner && isPartner) {
            await loadSettings();
            return;
        }
        render();
    });

    render();
})();
