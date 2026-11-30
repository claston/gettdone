import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
const suspicious =
  /\u00c3[\u0080-\u00bf]|\u00c2[\u0080-\u00bf]|\u00e2[\u0080\u20ac]|\ufffd/;
let failed = false;
async function scan(dir) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    if (
      [
        "node_modules",
        "dist",
        ".git",
        "test-results",
        "playwright-report",
        ".runtime",
        ".vite",
      ].includes(entry.name)
    )
      continue;
    const file = path.join(dir, entry.name);
    if (entry.isDirectory()) await scan(file);
    else if (/\.(tsx?|jsx?|mjs|css|html|md)$/.test(file)) {
      const bytes = await readFile(file);
      let source;
      try {
        source = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      } catch {
        console.error(`UTF-8 inválido: ${file}`);
        failed = true;
        continue;
      }
      if (suspicious.test(source)) {
        console.error(`Possível mojibake: ${file}`);
        failed = true;
      }
    }
  }
}
await scan(".");
if (failed) process.exitCode = 1;
else console.log("UTF-8 e mojibake: nenhum problema encontrado.");
