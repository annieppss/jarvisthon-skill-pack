import fs from "node:fs/promises";
import { createRequire } from "node:module";
import { basename, dirname, extname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [inputName, outputName, modulesDirectory] = process.argv.slice(2);
const currency = '#,##0;(#,##0);0';

function safeCell(value) {
  if (typeof value === "string" && value.trimStart().startsWith("=")) {
    return "'" + value;
  }
  return value;
}

function formatSheet(sheet, rowCount, columnCount) {
  const area = sheet.getRangeByIndexes(0, 0, rowCount, columnCount);
  area.format.font.name = "Arial";
  area.format.font.size = 10;
  area.format.verticalAlignment = "center";
  const header = sheet.getRangeByIndexes(0, 0, 1, columnCount);
  header.format.fill = "#233b32";
  header.format.font.color = "#ffffff";
  header.format.font.bold = true;
  header.format.rowHeight = 24;
  area.format.autofitColumns();
  sheet.showGridLines = false;
  if (["Raw", "Clean", "Data_Quality"].includes(sheet.name)) {
    sheet.freezePanes.freezeRows(1);
  }
  if (sheet.name === "Dashboard") {
    sheet.getRange("A:A").format.columnWidth = 34;
    sheet.getRange("B:B").format.columnWidth = 27;
    sheet.getRange("B2:B6").setNumberFormat(currency);
    sheet.getRange("B7").setNumberFormat("#,##0.00");
    sheet.getRange("B8").setNumberFormat("0.00%");
  }
  if (sheet.name === "Pivot" && rowCount > 1) {
    sheet.getRangeByIndexes(1, 1, rowCount - 1, 3).setNumberFormat(currency);
  }
}

async function main() {
  if (!inputName || !outputName || extname(outputName).toLowerCase() !== ".xlsx") {
    throw new Error("Usage: node build-workbook.mjs <analysis-data.json> <analysis.xlsx> [node_modules]");
  }
  if (resolve(inputName) === resolve(outputName)) {
    throw new Error("Use different input and output files.");
  }
  const modulePath = modulesDirectory
    ? pathToFileURL(createRequire(join(resolve(modulesDirectory), "package.json")).resolve("@oai/artifact-tool")).href
    : "@oai/artifact-tool";
  const { FileBlob, SpreadsheetFile, Workbook } = await import(modulePath);
  const sheets = JSON.parse(await fs.readFile(inputName, "utf8"));
  const workbook = Workbook.create();
  for (const [name, rows] of Object.entries(sheets)) {
    const sheet = workbook.worksheets.add(name);
    sheet.getRangeByIndexes(0, 0, rows.length, rows[0].length).values = rows.map((row) => row.map(safeCell));
    formatSheet(sheet, rows.length, rows[0].length);
  }
  const output = resolve(outputName);
  await fs.mkdir(dirname(output), { recursive: true });
  const stage = await fs.mkdtemp(join(dirname(output), ".xlsx-"));
  try {
    const temporaryFile = join(stage, basename(output));
    const file = await SpreadsheetFile.exportXlsx(workbook);
    await file.save(temporaryFile);
    const reopened = await SpreadsheetFile.importXlsx(await FileBlob.load(temporaryFile));
    for (const [name, expected] of Object.entries(sheets)) {
      const sheet = reopened.worksheets.getItem(name);
      const actual = sheet.getRangeByIndexes(0, 0, expected.length, expected[0].length).values;
      for (const [rowIndex, row] of expected.entries()) {
        for (const [columnIndex, value] of row.entries()) {
          const found = actual[rowIndex][columnIndex] ?? "";
          if (found !== value && found !== safeCell(value)) {
            throw new Error(`${name} row ${rowIndex + 1}, column ${columnIndex + 1} differs after reopening.`);
          }
        }
      }
    }
    await fs.rename(temporaryFile, output);
  } finally {
    await fs.rm(stage, { recursive: true, force: true });
  }
  console.log("XLSX 저장·재열기·데이터 대조 PASS");
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 2;
});
