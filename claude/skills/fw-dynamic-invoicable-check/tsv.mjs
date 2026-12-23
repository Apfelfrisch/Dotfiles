import { readFileSync, writeFileSync } from "node:fs";

export const readTsv = (path) => {
    const lines = readFileSync(path, "utf8")
        .split(/\r?\n/)
        .filter((line) => line.replace(/\t/g, "").trim() !== "");
    const [header = [], ...rows] = lines.map((line) => line.split("\t"));
    return { header, rows };
};

export const writeTsv = (path, header, rows) =>
    writeFileSync(path, `${[header, ...rows].map((cells) => cells.join("\t")).join("\n")}\n`);
