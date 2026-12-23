(async () => {
    const TARIFF_PAGE_SIZE = 5;

    const CONTROLLABLE_DEVICE_TARIFF = /Wärme \+|Mobil \+/;

    const anyOf = (label, keys) => ({ label, keys });

    const gridBaseFee = anyOf("Netz-Grundpreis", ["baseFee"]);
    const gridBaseFeeRequired = (tariff) =>
        tariff.paragraph_14a_module !== "two" && !CONTROLLABLE_DEVICE_TARIFF.test(tariff.name);

    const REQUIRED = {
        slp: (tariff) => [
            anyOf("Arbeitspreis Versorger", ["supplierWorkingPrice", "supplierPurchasePrice"]),
            anyOf("Grundpreis Versorger", ["supplierBasePrice"]),
            anyOf("Stromsteuer", ["energyFee"]),
            anyOf("Wirkarbeit", ["workingPrice", "workingPriceHighLoad", "workingPriceLowLoad"]),
            ...(gridBaseFeeRequired(tariff) ? [gridBaseFee] : []),
            anyOf("Konzessionsabgabe", ["concessionFee"]),
            anyOf("KWKG", ["kwkFee"]),
            anyOf("Offshore", ["offshoreFee"]),
            anyOf("§19 StromNEV", ["sku"]),
        ],
        rlm: () => [
            anyOf("Arbeitspreis Versorger", ["supplierWorkingPrice", "supplierPurchasePrice"]),
            anyOf("Grundpreis Versorger", ["supplierBasePrice"]),
            anyOf("Stromsteuer", ["energyFee"]),
        ],
    };

    const HINTS = {
        slp: (tariff) => [
            anyOf("Messstellenbetrieb", ["measuringFee", "measuringPointFee"]),
            ...(CONTROLLABLE_DEVICE_TARIFF.test(tariff.name) ? [gridBaseFee] : []),
        ],
        rlm: () => [],
    };

    const pad = (n) => String(n).padStart(2, "0");
    const isoDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    const today = isoDate(new Date());
    const month = today.slice(0, 7);

    const pageEl = document.querySelector("script[data-page]") ?? document.getElementById("app");
    const initialPage = JSON.parse(pageEl.tagName === "SCRIPT" ? pageEl.textContent : pageEl.dataset.page);

    const inertiaProps = async (path, params, partial) => {
        const url = `${path}?${new URLSearchParams(params)}`;
        const response = await fetch(url, {
            headers: {
                "X-Inertia": "true",
                "X-Inertia-Version": initialPage.version ?? "",
                "X-Requested-With": "XMLHttpRequest",
                Accept: "text/html, application/xhtml+xml",
                ...(partial
                    ? { "X-Inertia-Partial-Component": partial.component, "X-Inertia-Partial-Data": partial.data }
                    : {}),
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

    const loadDueRows = async () => {
        const rows = [];
        for (let page = 1, lastPage = 1; page <= lastPage; page++) {
            const props = await inertiaProps("/contract/due-invoice", {
                "due-invoice-filter[interval]": "monthly",
                month,
                page: String(page),
            });
            rows.push(...props.dueInvoices.data);
            lastPage = props.dueInvoices.last_page;
        }
        return rows;
    };

    const billingType = async (deliveryPointId, periodUntil) => {
        const { meters } = await api(`/api/delivery-point/${deliveryPointId}/meter`);
        const active = meters
            .filter((m) => m.valid_from && m.valid_from <= periodUntil)
            .sort((a, b) => b.valid_from.localeCompare(a.valid_from))[0];
        return active?.type === "LAZ" ? "rlm" : "slp";
    };

    const addDays = (ymd, days) => {
        const d = new Date(`${ymd}T00:00:00`);
        d.setDate(d.getDate() + days);
        return isoDate(d);
    };

    const overlaps = (tariff, from, until) =>
        tariff.valid_from <= until && (tariff.valid_until === null || tariff.valid_until >= from);

    const tariffsUntil = async (deliveryPointId, from, until) => {
        const found = [];
        for (let page = 1; ; page++) {
            const props = await inertiaProps(
                `/delivery-point/${deliveryPointId}/tariffs`,
                { "customer-tariff-page": String(page) },
                { component: "customer::delivery-point/delivery-point-show", data: "tariffs" },
            );
            const tariffs = props.tariffs ?? [];
            found.push(...tariffs.filter((t) => t.valid_from <= until));
            const reachedPeriodStart = tariffs.some((t) => t.valid_from <= from);
            if (tariffs.length < TARIFF_PAGE_SIZE || reachedPeriodStart) {
                return found;
            }
        }
    };

    const uncoveredRanges = (tariffs, from, until) => {
        const gaps = [];
        let cursor = from;
        for (const t of tariffs.toSorted((a, b) => a.valid_from.localeCompare(b.valid_from))) {
            if (cursor > until) {
                break;
            }
            if (t.valid_from > cursor) {
                gaps.push({ from: cursor, until: addDays(t.valid_from, -1) });
            }
            const next = t.valid_until === null ? addDays(until, 1) : addDays(t.valid_until, 1);
            cursor = next > cursor ? next : cursor;
        }
        if (cursor <= until) {
            gaps.push({ from: cursor, until });
        }
        return gaps;
    };

    const tariffSituation = (row, tariffs) => {
        const covering = tariffs.filter((t) => overlaps(t, row.period_from, row.period_until));
        const gaps = uncoveredRanges(covering, row.period_from, row.period_until);
        const newest = tariffs[0] ?? null;
        const periodRunning = row.period_until >= today;
        const awaitsExtension =
            gaps.length > 0 &&
            periodRunning &&
            newest?.type === "dynamic" &&
            gaps.every((gap) => newest.valid_until !== null && gap.from > newest.valid_until);

        if (gaps.length === 0) {
            return { kind: "covered", checked: covering, gaps };
        }
        if (awaitsExtension) {
            return { kind: "awaitsExtension", checked: covering.length > 0 ? covering : [newest], gaps };
        }
        return { kind: "gap", checked: covering, gaps };
    };

    const componentKeys = async (tariff) => {
        const bodies = await Promise.all(
            tariff.prices.map((price) => api(`/api/contract/tariff/${price.id}/component`)),
        );
        return new Set(bodies.flatMap((body) => body.components.map((c) => c.key)));
    };

    const unmet = (requirements, keys) =>
        requirements.filter(({ keys: anyKeys }) => !anyKeys.some((key) => keys.has(key))).map(({ label }) => label);

    const describeTariff = (t) =>
        `${t.name} (${t.type}${t.filter === "fix" ? ", fix" : ""}, ${t.valid_from} – ${t.valid_until ?? "offen"})`;

    const describeGaps = (gaps) => gaps.map((g) => `${g.from} – ${g.until}`).join(", ");

    const checkTariff = async (tariff, billing) => {
        const keys = await componentKeys(tariff);
        return {
            tariff: describeTariff(tariff),
            missing: unmet(REQUIRED[billing](tariff), keys),
            hints: unmet(HINTS[billing](tariff), keys),
        };
    };

    const joinPerTariff = (checks, field) =>
        checks
            .filter((c) => c[field].length > 0)
            .map((c) => (checks.length > 1 ? `${c.tariff}: ${c[field].join(", ")}` : c[field].join(", ")))
            .join("; ");

    const coverageProblem = (situation) => {
        if (situation.kind !== "gap") {
            return "";
        }
        const dynamic = situation.checked.some((t) => t.type === "dynamic");
        return `kein Tarif ${describeGaps(situation.gaps)}${dynamic ? " (Tarif berechnen)" : ""}`;
    };

    const checkRow = async (row) => {
        const result = {
            contract_no: row.contract_no,
            delivery_point_id: row.meterpoint_id,
            customer: row.company || [row.first_name, row.last_name].filter(Boolean).join(" "),
            period_from: row.period_from,
            period_until: row.period_until,
            billing: "",
            tariffs: "",
            missing: "",
            hints: "",
            awaits_extension: "",
            plausible: "nein",
            error: "",
        };
        try {
            const [billing, tariffs] = await Promise.all([
                billingType(row.meterpoint_id, row.period_until),
                tariffsUntil(row.meterpoint_id, row.period_from, row.period_until),
            ]);
            result.billing = billing;
            const situation = tariffSituation(row, tariffs);
            if (situation.kind === "awaitsExtension") {
                result.awaits_extension = `kein Tarif ${describeGaps(situation.gaps)}, geprüft gegen die letzte Version`;
            }
            const checks = await Promise.all(situation.checked.map((t) => checkTariff(t, billing)));
            result.tariffs = checks.map((c) => c.tariff).join("; ");
            result.missing = [coverageProblem(situation), joinPerTariff(checks, "missing")].filter(Boolean).join("; ");
            result.hints = joinPerTariff(checks, "hints");
            result.plausible = result.missing === "" ? "ja" : "nein";
        } catch (e) {
            result.error = String(e.message ?? e);
        }
        return result;
    };

    const dueRows = await loadDueRows();
    const rows = await inBatches(dueRows, checkRow);
    const implausible = rows.filter((r) => r.plausible !== "ja");

    window.__tariffComponentCheck = { today, month, rows, implausible };

    return {
        month,
        checked: rows.length,
        plausible: rows.length - implausible.length,
        implausible: implausible.length,
        errors: rows.filter((r) => r.error).length,
        withHints: rows.filter((r) => r.hints).length,
        awaitingExtension: rows.filter((r) => r.awaits_extension).length,
    };
})();
