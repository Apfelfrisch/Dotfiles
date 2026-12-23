(async () => {
    const sheetContracts = window.__sheetContracts;
    if (!Array.isArray(sheetContracts)) {
        throw new Error("window.__sheetContracts is not set");
    }

    const pad = (n) => String(n).padStart(2, "0");
    const isoDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    const localMidnight = (ymd) => new Date(`${ymd}T00:00:00`);
    const addDays = (ymd, days) => {
        const d = localMidnight(ymd);
        d.setDate(d.getDate() + days);
        return isoDate(d);
    };

    const now = new Date();
    const today = isoDate(now);
    const month = today.slice(0, 7);
    const checkedAt = today;

    const pageEl = document.querySelector("script[data-page]") ?? document.getElementById("app");
    const initialPage = JSON.parse(pageEl.tagName === "SCRIPT" ? pageEl.textContent : pageEl.dataset.page);

    const inertiaProps = async (path, params) => {
        const url = `${path}?${new URLSearchParams(params)}`;
        const response = await fetch(url, {
            headers: {
                "X-Inertia": "true",
                "X-Inertia-Version": initialPage.version ?? "",
                "X-Requested-With": "XMLHttpRequest",
                Accept: "text/html, application/xhtml+xml",
            },
        });
        if (!response.ok) {
            throw new Error(`${response.status} ${url}`);
        }
        return (await response.json()).props;
    };

    const api = async (url) => {
        const response = await fetch(url, {
            headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" },
        });
        if (!response.ok) {
            throw new Error(`${response.status} ${url}`);
        }
        return response.json();
    };

    const inBatches = async (items, fn, size = 5) => {
        const results = [];
        for (let i = 0; i < items.length; i += size) {
            results.push(...(await Promise.all(items.slice(i, i + size).map(fn))));
        }
        return results;
    };

    const dueRows = [];
    for (let page = 1, lastPage = 1; page <= lastPage; page++) {
        const props = await inertiaProps("/contract/due-invoice", {
            "due-invoice-filter[interval]": "monthly",
            month,
            page: String(page),
        });
        dueRows.push(...props.dueInvoices.data);
        lastPage = props.dueInvoices.last_page;
    }

    const loadDeliveryPoint = async (row) => {
        try {
            return { row, dp: await inertiaProps(`/delivery-point/${row.meterpoint_id}`, {}), error: "" };
        } catch (e) {
            return { row, dp: null, error: String(e.message ?? e) };
        }
    };

    const deliveryStart = (dp) => String(dp?.delivery_point?.delivery_start ?? "").slice(0, 10);

    const startedRows = dueRows.filter((row) => row.period_from < today);
    const duePeriods = (await inBatches(startedRows, loadDeliveryPoint))
        .filter(({ row, dp, error }) => error || deliveryStart(dp) === row.period_from)
        .map((period) => ({ ...period, due: true }));

    const dueContracts = new Set(duePeriods.map(({ row }) => String(row.contract_no)));
    const sheetOnlyRows = sheetContracts
        .filter((contract) => !dueContracts.has(String(contract.contract_no)))
        .map(({ delivery_point_id, customer, ...contract }) => ({
            ...contract,
            meterpoint_id: delivery_point_id,
            company: customer,
        }));
    const sheetOnlyPeriods = (await inBatches(sheetOnlyRows, loadDeliveryPoint)).map((period) => ({
        ...period,
        due: false,
    }));

    const checkUntil = (row) => {
        const afterPeriod = addDays(row.period_until.slice(0, 10), 1);
        return afterPeriod < today ? afterPeriod : today;
    };

    const findStartReading = async (deliveryPointId, periodFrom) => {
        for (let page = 1, lastPage = 1; page <= lastPage; page++) {
            const body = await api(`/api/delivery-point/${deliveryPointId}/meter-reading?page=${page}`);
            const readings = body.meters_readings.data;
            lastPage = body.meters_readings.last_page;

            const start = readings.find((r) => r.reason === "SMV" && r.reading_date.slice(0, 10) === periodFrom);
            if (start) {
                return start;
            }
            if (readings.length > 0 && readings[readings.length - 1].reading_date.slice(0, 10) < periodFrom) {
                return null;
            }
        }
        return null;
    };

    const marketPartnerNames = new Map();
    const marketPartnerName = (code) => {
        if (!marketPartnerNames.has(code)) {
            marketPartnerNames.set(
                code,
                inertiaProps(`/market-partner/${code}`, {}).then((props) => props.marketPartner?.name ?? null),
            );
        }
        return marketPartnerNames.get(code);
    };

    const describeMsb = async (code) => {
        if (!code) {
            return "";
        }
        const name = await marketPartnerName(code).catch(() => null);
        return name ? `${name} (${code})` : String(code);
    };

    const contractEmail = (contractNo) =>
        inertiaProps(`/contract/${contractNo}`, {})
            .then((props) => props.contract?.email ?? "")
            .catch(() => "");

    const monthsCovering = (from, until) => {
        const months = [];
        for (let d = localMidnight(`${from.slice(0, 7)}-01`); d < localMidnight(until); d.setMonth(d.getMonth() + 1)) {
            months.push([d.getFullYear(), d.getMonth() + 1]);
        }
        return months;
    };

    const loadProfileCoverage = async (malo, from, until) => {
        const bodies = await Promise.all(
            monthsCovering(from, until).map(([year, monthNo]) =>
                api(`/api/ediitems/mscons/load-profile/malo/${malo}/${year}/${monthNo}`),
            ),
        );
        const fromDate = localMidnight(from);
        const untilDate = localMidnight(until);
        const starts = new Set(
            bodies
                .flatMap((body) => body.positions)
                .map((p) => new Date(p.from))
                .filter((start) => start >= fromDate && start < untilDate)
                .map((start) => start.getTime()),
        );
        const expected = Math.round((untilDate - fromDate) / 900000);
        return { count: starts.size, expected };
    };

    const checkRow = async ({ row, dp, error, due }) => {
        const result = {
            checked_at: checkedAt,
            due,
            contract_no: row.contract_no,
            delivery_point_id: row.meterpoint_id,
            customer: row.company || [row.first_name, row.last_name].filter(Boolean).join(" "),
            email: await contractEmail(row.contract_no),
            malo: "",
            period_from: row.period_from,
            period_until: row.period_until,
            check_until: checkUntil(row),
            smart_meter: "",
            meter_types: "",
            msb: "",
            start_reading: "",
            load_profile: "",
            invoicable: "nein",
            error,
        };
        if (error) {
            return result;
        }

        try {
            const [meters, startReading] = await Promise.all([
                api(`/api/delivery-point/${row.meterpoint_id}/meter`),
                findStartReading(row.meterpoint_id, row.period_from),
            ]);

            const gatewayNo = (meter) =>
                meter.gateway_no || meter.devices.find((d) => d.gateway_device_no)?.gateway_device_no || null;
            const isSmartMeter = (meter) => {
                if (meter.type === "LAZ") {
                    return true;
                }
                return ["MME", "EHZ"].includes(meter.type) && gatewayNo(meter) !== null;
            };
            const types = [
                ...new Set(meters.meters.map((m) => (gatewayNo(m) ? `${m.type} (SMGW ${gatewayNo(m)})` : m.type))),
            ];
            const hasSmartMeter = meters.meters.some(isSmartMeter);
            const malo = dp.malo?.id ?? "";
            result.malo = malo;
            result.meter_types = types.join(", ");
            result.msb = await describeMsb(dp.malo?.assigned_mpo);
            result.smart_meter = hasSmartMeter ? "ja" : "nein";
            result.start_reading = startReading
                ? `ja (${startReading.reading_date.slice(0, 10)}: ${startReading.reading.one})`
                : "fehlt";

            let loadProfileOk = false;
            if (!malo) {
                result.load_profile = "keine MaLo";
            } else {
                const { count, expected } = await loadProfileCoverage(malo, row.period_from, result.check_until);
                loadProfileOk = count >= expected;
                if (count === 0) {
                    result.load_profile = `fehlt (0 von ${expected})`;
                } else if (loadProfileOk) {
                    result.load_profile = `vollständig (${count} von ${expected})`;
                } else {
                    result.load_profile = `teilweise (${count} von ${expected})`;
                }
            }

            result.invoicable = hasSmartMeter && startReading && loadProfileOk ? "ja" : "nein";
        } catch (e) {
            result.error = String(e.message ?? e);
        }

        return result;
    };

    const results = await inBatches([...duePeriods, ...sheetOnlyPeriods], checkRow);

    window.__dynamicInvoicable = {
        today,
        totalRows: dueRows.length,
        startedRows: startedRows.length,
        matchedRows: results.length,
        sheetOnly: results.filter((r) => !r.due).map((r) => ({ contract_no: r.contract_no, invoicable: r.invoicable })),
        invoicable: results.filter((r) => r.invoicable === "ja").length,
        errors: results.filter((r) => r.error).length,
        rows: results,
    };

    return { ...window.__dynamicInvoicable, rows: undefined };
})();
