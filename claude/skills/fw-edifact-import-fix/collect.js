(async () => {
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

    const logEntries = [];
    for (let page = 1; ; page++) {
        const props = await inertiaProps("/site/log", {
            "log-filter[channel]": "edifact",
            "log-filter[message]": "not parse to Database",
            page: String(page),
        });
        const items = props.items;
        logEntries.push(...items.data);
        if (page >= (items.last_page ?? 1)) {
            break;
        }
    }

    const unbRefOf = (filename) => filename.replace(/\.[^.]+$/, "").split("_").pop();

    const failures = [];
    for (const entry of logEntries) {
        const context = entry.context ?? {};
        const filename = String(context.filename ?? "");
        const unbRef = unbRefOf(filename);
        const failure = {
            row: entry.row,
            datetime: entry.datetime,
            filename,
            unb_ref: unbRef,
            error: context.message ?? context.exception?.message ?? "",
            exception_class: context.exception?.class ?? "",
            exception_file: String(context.exception?.file ?? "").replace(/^.*?\/(vendor|app|modules)\//, "$1/"),
            envelopes: [],
        };

        if (unbRef === "") {
            failures.push(failure);
            continue;
        }

        try {
            const props = await inertiaProps("/ediitems/envelope/inbox", {
                "edifact-filter[state]": "all",
                "edifact-filter[unb_ref]": unbRef,
            });
            failure.envelopes = (props.items?.data ?? [])
                .filter((envelope) => envelope.filename === filename || envelope.unb_ref === unbRef)
                .map((envelope) => ({
                    id: envelope.id,
                    content_type: envelope.content_type,
                    sub_type: envelope.sub_type,
                    sender: envelope.sender,
                    received_at: envelope.received_at,
                    processed: envelope.processed,
                    control: envelope.control,
                }));
        } catch (error) {
            failure.lookup_error = String(error);
        }

        failures.push(failure);
    }

    window.__edifactImportFix = { failures };

    return failures;
})();
