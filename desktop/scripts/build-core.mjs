// Builds the Python core (desktop/sidecar) into sidecar/dist/fetchjav-core
// with PyInstaller from the sidecar's own venv. Run: npm run build:core
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const sidecar = join(dirname(fileURLToPath(import.meta.url)), "..", "sidecar");
const python =
  process.env.FETCHJAV_PYTHON ||
  (process.platform === "win32"
    ? join(sidecar, ".venv", "Scripts", "python.exe")
    : join(sidecar, ".venv", "bin", "python"));

if (!existsSync(python)) {
  console.error(`No Python at ${python}. Create the venv first (see desktop/README.md).`);
  process.exit(1);
}

const run = (args) => {
  const r = spawnSync(python, args, { cwd: sidecar, stdio: "inherit" });
  if (r.status !== 0) process.exit(r.status ?? 1);
};

run(["-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", "requirements.txt"]);
run(["-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", "dist", "--workpath", "build", "fetchjav-core.spec"]);
console.log(`Python core built in ${join(sidecar, "dist", "fetchjav-core")}`);
