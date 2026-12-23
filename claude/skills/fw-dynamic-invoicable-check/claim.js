(async () => {
    const CLAIM_AFTER_DAYS = 5;
    const LOAD_PROFILE_OBIS = "1-1:1.29.0";

    const state = window.__dynamicInvoicable;
    const today = state.today;
    const localMidnight = (ymd) => new Date(`${ymd}T00:00:00`);
    const daysSince = (ymd) => Math.round((localMidnight(today) - localMidnight(ymd)) / 86400000);

    const pageEl = document.querySelector("script[data-page]") ?? document.getElementById("app");
    const initialPage = JSON.parse(pageEl.tagName === "SCRIPT" ? pageEl.textContent : pageEl.dataset.page);

    const api = async (url) => {
        const response = await fetch(url, {
            headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" },
        });
        if (!response.ok) {
            throw new Error(`${response.status} ${url}`);
        }
        return response.json();
    };

    const loadComplaints = async () => {
        const response = await fetch("/ediitems/orders/value-complaints", {
            headers: {
                "X-Inertia": "true",
                "X-Inertia-Version": initialPage.version ?? "",
                "X-Requested-With": "XMLHttpRequest",
                Accept: "text/html, application/xhtml+xml",
            },
        });
        if (!response.ok) {
            throw new Error(`${response.status} /ediitems/orders/value-complaints`);
        }
        const complaints = (await response.json()).props.complaints;
        return Array.isArray(complaints) ? complaints : complaints.data;
    };

    const xsrfToken = () => {
        const cookie = document.cookie.split("; ").find((c) => c.startsWith("XSRF-TOKEN="));
        return cookie ? decodeURIComponent(cookie.slice("XSRF-TOKEN=".length)) : "";
    };

    const post = async (url, data) => {
        const response = await fetch(url, {
            method: "POST",
            redirect: "manual",
            headers: {
                "Content-Type": "application/json",
                Accept: "application/json",
                "X-Requested-With": "XMLHttpRequest",
                "X-XSRF-TOKEN": xsrfToken(),
            },
            body: JSON.stringify(data),
        });
        if (response.type === "opaqueredirect" || response.ok) {
            return;
        }
        let message = `${response.status}`;
        try {
            const body = await response.json();
            message = Object.values(body.errors ?? {}).flat().join(", ") || body.message || message;
        } catch {}
        throw new Error(message);
    };

    const sameLocation = (complaint, row) =>
        String(complaint.malo) === String(row.malo) || complaint.meterpoint_id === row.delivery_point_id;

    const existingStartReadingClaim = (complaints, row) =>
        complaints.find(
            (c) =>
                c.data_type === "Z12" &&
                sameLocation(c, row) &&
                String(c.reading_at ?? "").slice(0, 10) === row.period_from,
        );

    const existingLoadProfileClaim = (complaints, row) =>
        complaints.find(
            (c) =>
                c.data_type === "Z11" &&
                sameLocation(c, row) &&
                String(c.reading_start ?? "").slice(0, 10) < row.check_until &&
                String(c.reading_end ?? "").slice(0, 10) > row.period_from,
        );

    const claimStartReading = async (row) => {
        const registers = await api(
            `/api/ediitems/orders/missing-reading/${row.delivery_point_id}/registers?reading_at=${row.period_from}`,
        );
        if (registers.obis.length === 0) {
            throw new Error("keine Register zum Ablesedatum");
        }
        await post(`/ediitems/orders/missing-reading/${row.delivery_point_id}`, {
            reading_at: row.period_from,
            obis: registers.obis,
            description: null,
        });
    };

    const claimLoadProfile = async (row) => {
        await post("/ediitems/orders/value-complaints", {
            malo: String(row.malo),
            reason: "Z06",
            obis: LOAD_PROFILE_OBIS,
            from: `${row.period_from}T00:00`,
            until: `${row.check_until}T00:00`,
            description: null,
        });
    };

    const describeExisting = (complaint) => {
        const date = String(complaint.created_at).slice(0, 10);
        if (complaint.state === "failed") {
            return `${date} abgelehnt (APERAK ${complaint.aperak?.error_code ?? "?"})`;
        }
        if (complaint.state === "rejected") {
            return `${date} abgelehnt (${complaint.rejection ?? "ORDRSP"})`;
        }
        return date;
    };

    const claim = async (row, existing, place) => {
        if (existing) {
            return describeExisting(existing);
        }
        if (!row.due) {
            return "";
        }
        try {
            await place();
            return today;
        } catch (e) {
            return `Fehler: ${e.message ?? e}`;
        }
    };

    const complaints = await loadComplaints();
    const claimed = [];
    const recordClaim = (entry) => {
        if (entry.result) {
            claimed.push(entry);
        }
    };

    for (const row of state.rows) {
        row.start_reading_claimed_at = "";
        row.load_profile_claimed_at = "";

        if (row.error || !row.malo || row.smart_meter !== "ja") {
            continue;
        }

        if (row.start_reading === "fehlt" && daysSince(row.period_from) > CLAIM_AFTER_DAYS) {
            const existing = existingStartReadingClaim(complaints, row);
            row.start_reading_claimed_at = await claim(row, existing, () => claimStartReading(row));
            recordClaim({ contract_no: row.contract_no, type: "start_reading", result: row.start_reading_claimed_at, existing: !!existing });
        }

        if (row.load_profile.startsWith("fehlt") && daysSince(row.period_from) > CLAIM_AFTER_DAYS) {
            const existing = existingLoadProfileClaim(complaints, row);
            row.load_profile_claimed_at = await claim(row, existing, () => claimLoadProfile(row));
            recordClaim({ contract_no: row.contract_no, type: "load_profile", result: row.load_profile_claimed_at, existing: !!existing });
        }
    }

    const columns = [
        "checked_at",
        "contract_no",
        "delivery_point_id",
        "customer",
        "email",
        "malo",
        "period_from",
        "period_until",
        "smart_meter",
        "meter_types",
        "msb",
        "start_reading",
        "load_profile",
        "invoicable",
        "error",
        "start_reading_claimed_at",
        "load_profile_claimed_at",
    ];
    const clean = (v) => String(v ?? "").replace(/[\t\r\n]+/g, " ").replace(/^([=+\-@])/, "'$1");

    state.claimed = claimed;
    state.header = columns.join("\t");
    state.body = state.rows.map((r) => columns.map((c) => clean(r[c])).join("\t")).join("\n");

    return { claimed, header: state.header, body: state.body };
})();
