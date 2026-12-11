// Copies the planner's Python into public/py so the browser can run it with Pyodide.
import { readdirSync, mkdirSync, copyFileSync, writeFileSync } from "node:fs";
const src = new URL("../../loadwise/", import.meta.url);
const dst = new URL("../public/py/loadwise/", import.meta.url);
mkdirSync(dst, { recursive: true });
const files = readdirSync(src).filter((f) => f.endsWith(".py"));
for (const f of files) copyFileSync(new URL(f, src), new URL(f, dst));
writeFileSync(new URL("../files.json", dst), JSON.stringify(files));
