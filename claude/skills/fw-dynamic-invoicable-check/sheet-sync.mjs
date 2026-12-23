import { readFileSync } from "node:fs";
import { readTsv } from "./tsv.mjs";

const usages = {
    contracts: { args: ["valuesPath"], line: "contracts <a-to-q.json>" },
    plan: { args: ["runPath", "valuesPath", "tab"], line: "plan <run.tsv> <a-to-q.json> <tab>" },
    prune: { args: ["valuesPath", "sheetId"], line: "prune <a-to-q.json> <sheetId>" },
    verify: { args: ["runPath", "valuesPath"], line: "verify <run.tsv> <a-to-q.json>" },
};

const [command, ...positional] = process.argv.slice(2);
const usage = usages[command];
if (!usage || positional.length < usage.args.length) {
    console.error(["usage:", ...Object.values(usages).map(({ line }) => `  node sheet-sync.mjs ${line}`)].join("\n"));
    process.exit(1);
}
const args = Object.fromEntries(usage.args.map((name, i) => [name, positional[i]]));

const fail = (report) => {
    console.error(JSON.stringify(report));
    process.exit(1);
};

const columnLetter = (index) => {
    let letter = "";
    for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) {
        letter = String.fromCharCode(65 + ((n - 1) % 26)) + letter;
    }
    return letter;
};

const readValues = (path) => {
    const json = JSON.parse(readFileSync(path, "utf8"));
    return Array.isArray(json) ? json : (json.values ?? []);
};

const asDisplayed = (value) => String(value ?? "").replace(/^'/, "");

const isInvoicable = (value) => asDisplayed(value).trim() === "ja";

const isFilled = (row) => row?.some((value) => String(value).trim());

const requiredColumn = (header, name) => {
    const index = header.findIndex((column) => asDisplayed(column) === name);
    if (index < 0) {
        fail({ error: `column "${name}" not found in the header` });
    }
    return index;
};

const sheetRowsByContract = (sheet, contractColumn) => {
    const rows = new Map();
    sheet.forEach((row, i) => {
        const contractNo = String(row?.[contractColumn] ?? "").trim();
        if (i > 0 && contractNo) {
            rows.set(contractNo, [...(rows.get(contractNo) ?? []), i + 1]);
        }
    });
    return rows;
};

const contracts = () => {
    const [header = [], ...rows] = readValues(args.valuesPath);
    if (!isFilled(header)) {
        console.log("[]");
        return;
    }
    const names = ["contract_no", "delivery_point_id", "customer", "period_from", "period_until"];
    const columns = names.map((name) => [name, requiredColumn(header, name)]);
    const numeric = new Set(["contract_no", "delivery_point_id"]);
    const listed = rows
        .map((row) =>
            Object.fromEntries(
                columns.map(([name, column]) => {
                    const value = asDisplayed(row?.[column]).trim();
                    return [name, numeric.has(name) ? Number(value) : value];
                }),
            ),
        )
        .filter(({ contract_no }) => contract_no);

    const isDate = (value) => /^\d{4}-\d{2}-\d{2}$/.test(value);
    const invalid = listed.filter(
        (c) => !Number.isInteger(c.contract_no) || !(c.delivery_point_id > 0) || !isDate(c.period_from) || !isDate(c.period_until),
    );
    if (invalid.length > 0) {
        fail({ error: "sheet rows without a usable delivery point or period", invalid });
    }
    console.log(JSON.stringify(listed));
};

const loadRun = () => {
    const run = readTsv(args.runPath);
    const contractColumn = requiredColumn(run.header, "contract_no");
    const invoicableColumn = requiredColumn(run.header, "invoicable");
    const rows = [...new Map(run.rows.map((cells) => [cells[contractColumn], cells])).values()];
    return { header: run.header, rows, contractColumn, invoicableColumn };
};

const headerMismatches = (header, sheet) =>
    header
        .map((column, i) => ({ cell: `${columnLetter(i)}1`, expected: column, actual: asDisplayed(sheet[0]?.[i]) }))
        .filter(({ expected, actual }) => expected !== actual);

const plan = () => {
    const run = loadRun();
    const sheet = readValues(args.valuesPath);
    const mismatches = sheet.some(isFilled) ? headerMismatches(run.header, sheet) : [];
    if (mismatches.length > 0) {
        fail({ error: "the sheet's columns A–Q don't match this run's columns", mismatches });
    }

    const sheetRows = sheetRowsByContract(sheet, run.contractColumn);
    const duplicates = [...sheetRows]
        .filter(([, rows]) => rows.length > 1)
        .map(([contractNo, rows]) => ({ contract_no: contractNo, rows }));
    if (duplicates.length > 0) {
        fail({ error: "contract_no appears more than once in the sheet", duplicates });
    }

    const rowsToWrite = new Map([[1, run.header]]);
    let nextRow = Math.max(sheet.findLastIndex(isFilled) + 1, 1) + 1;
    const counts = { updated: 0, appended: 0, skippedInvoicable: 0 };

    for (const cells of run.rows) {
        const existingRow = sheetRows.get(cells[run.contractColumn])?.[0];
        if (existingRow) {
            rowsToWrite.set(existingRow, cells);
            counts.updated++;
        } else if (isInvoicable(cells[run.invoicableColumn])) {
            counts.skippedInvoicable++;
        } else {
            rowsToWrite.set(nextRow++, cells);
            counts.appended++;
        }
    }

    const width = run.header.length;
    const lastRow = Math.max(...rowsToWrite.keys());
    const values = Array.from({ length: lastRow }, (_, i) => {
        const cells = rowsToWrite.get(i + 1);
        return Array.from({ length: width }, (_, column) => (cells ? (cells[column] ?? "") : null));
    });

    console.error(JSON.stringify({ ...counts, untouched: sheetRows.size - counts.updated, lastRow }));
    console.log(JSON.stringify({ range: `'${args.tab.replaceAll("'", "''")}'!A1:${columnLetter(width - 1)}${lastRow}`, values }));
};

const contiguousRangesFromBottom = (rowNumbers) =>
    rowNumbers
        .toSorted((a, b) => b - a)
        .reduce((ranges, row) => {
            const last = ranges.at(-1);
            if (last && last.first === row + 1) {
                last.first = row;
            } else {
                ranges.push({ first: row, last: row });
            }
            return ranges;
        }, []);

const prune = () => {
    const sheet = readValues(args.valuesPath);
    const sheetId = Number(args.sheetId);
    if (!Number.isInteger(sheetId)) {
        fail({ error: `sheetId must be an integer, got "${args.sheetId}"` });
    }
    const contractColumn = requiredColumn(sheet[0] ?? [], "contract_no");
    const invoicableColumn = requiredColumn(sheet[0] ?? [], "invoicable");

    const removed = sheet
        .map((row, i) => ({ row: i + 1, contract_no: asDisplayed(row?.[contractColumn]), invoicable: row?.[invoicableColumn] }))
        .filter(({ row, invoicable }) => row > 1 && isInvoicable(invoicable))
        .map(({ row, contract_no }) => ({ row, contract_no }));

    const requests = contiguousRangesFromBottom(removed.map(({ row }) => row)).map(({ first, last }) => ({
        deleteDimension: { range: { sheetId, dimension: "ROWS", startIndex: first - 1, endIndex: last } },
    }));

    console.error(JSON.stringify({ removed }));
    console.log(JSON.stringify({ requests }));
};

const verify = () => {
    const run = loadRun();
    const sheet = readValues(args.valuesPath);
    const problems = headerMismatches(run.header, sheet);
    const sheetRows = sheetRowsByContract(sheet, run.contractColumn);

    sheet.forEach((row, i) => {
        if (i > 0 && isInvoicable(row?.[run.invoicableColumn])) {
            problems.push({ row: i + 1, contract_no: asDisplayed(row[run.contractColumn]), error: "invoicable row still in the sheet" });
        }
    });

    for (const cells of run.rows.filter((cells) => !isInvoicable(cells[run.invoicableColumn]))) {
        const contractNo = cells[run.contractColumn];
        const rows = sheetRows.get(contractNo) ?? [];
        if (rows.length !== 1) {
            problems.push({ contract_no: contractNo, rows });
            continue;
        }
        const actual = sheet[rows[0] - 1];
        cells.forEach((value, column) => {
            const expected = asDisplayed(value);
            const displayed = asDisplayed(actual[column]);
            if (expected !== displayed) {
                problems.push({ cell: `${columnLetter(column)}${rows[0]}`, expected, actual: displayed });
            }
        });
    }

    console.log(JSON.stringify({ checked: run.rows.length, problems }));
    if (problems.length > 0) {
        process.exit(1);
    }
};

({ contracts, plan, prune, verify })[command]();
