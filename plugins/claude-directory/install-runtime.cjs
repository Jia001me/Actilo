"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const { Readable } = require("node:stream");
const { pipeline } = require("node:stream/promises");
const { isReady, runtimePaths, sha256, windowsEnvironment } = require("./server/runtime.cjs");

async function download(artifact, target, host) {
    const url = new URL(artifact.url);
    if (url.protocol !== "https:" || url.hostname !== host || url.username || url.password || url.port) {
        throw new Error(`Unexpected dependency source: ${url}`);
    }
    const response = await fetch(url, { redirect: "error", signal: AbortSignal.timeout(150_000) });
    if (!response.ok || !response.body) {
        throw new Error(`Cannot download ${url}: HTTP ${response.status}`);
    }
    await pipeline(Readable.fromWeb(response.body), fs.createWriteStream(target, { flags: "wx" }));
    if (sha256(fs.readFileSync(target)) !== artifact.sha256) {
        throw new Error(`Dependency hash mismatch: ${url}`);
    }
}

function run(program, args, directory) {
    const result = spawnSync(program, args, {
        cwd: directory, env: windowsEnvironment(), stdio: "inherit", windowsHide: true, timeout: 240_000
    });
    if (result.error) {
        throw result.error;
    }
    if (result.status !== 0) {
        throw new Error(`Runtime setup failed: ${path.basename(program)} (exit ${result.status})`);
    }
}

function installRedistributable(tar, archive, candidate, staging, redistributable) {
    // Extract only the four app-local libraries selected in the lock from the verified Microsoft payload.
    const redist = path.join(staging, "redist");
    fs.mkdirSync(redist);
    run(tar, ["-xf", archive, "--strip-components", "7", "-C", redist, ...Object.values(redistributable.entries)], staging);
    for (const [name, expected] of Object.entries(redistributable.files)) {
        const dll = fs.readFileSync(path.join(redist, name));
        if (sha256(dll) !== expected) {
            throw new Error("Microsoft redistributable hash mismatch: " + name);
        }
        fs.writeFileSync(path.join(candidate, name), dll);
    }
}

function installPackages(runtime, candidate, packageManager, requirements, staging) {
    const { abi } = runtime.lock.python;
    fs.writeFileSync(path.join(candidate, `python${abi}._pth`),
        [`python${abi}.zip`, ".", "packages", "packages/win32", "packages/win32/lib", ""].join("\n"), "ascii");
    const uv = path.join(packageManager, `uv-${runtime.lock.uv.version}.data`, "scripts", "uv.exe");
    run(uv, ["--no-config", "--no-cache", "pip", "install", "--no-python-downloads", "--no-deps",
        "--only-binary", ":all:", "--require-hashes", "--no-index", "--link-mode", "copy",
        "--python", path.join(candidate, "python.exe"), "--target", path.join(candidate, "packages"),
        "-r", requirements], staging);

    // These upstream CLI stubs, IDE and service installers are outside the ui-core runtime.
    // PythonWin in particular imports the desktop IDE's MFC runtime.
    const packages = path.join(candidate, "packages");
    for (const directory of ["Scripts", "bin", "fastmcp/cli", "pythonwin"]) {
        fs.rmSync(path.join(packages, directory), { recursive: true, force: true });
    }
    for (const file of ["PyWin32.chm", "win32/pythonservice.exe"]) {
        fs.rmSync(path.join(packages, file), { force: true });
    }
}

async function install() {
    const runtime = runtimePaths(__dirname);
    if (isReady(runtime)) {
        return runtime.directory;
    }
    if (fs.existsSync(runtime.directory)) {
        throw new Error(`Incomplete runtime at ${runtime.directory}. Close the plugin and remove that runtime folder before retrying.`);
    }
    const requirements = path.join(__dirname, "requirements.lock");
    if (sha256(fs.readFileSync(requirements)) !== runtime.lock.requirements_sha256) {
        throw new Error("Actilo Directory wheel lock hash mismatch.");
    }

    fs.mkdirSync(runtime.parent, { recursive: true });
    if (fs.realpathSync(runtime.parent) !== path.join(fs.realpathSync(__dirname), ".actilo-runtime")) {
        throw new Error("The runtime directory must be within the plugin installation.");
    }
    const staging = fs.mkdtempSync(path.join(runtime.parent, "install-"));
    try {
        const pythonArchive = path.join(staging, "cpython.zip");
        const uvArchive = path.join(staging, "uv.whl");
        const redistArchive = path.join(staging, "microsoft-vc.vsix");
        await download(runtime.lock.python, pythonArchive, "www.python.org");
        await download(runtime.lock.uv, uvArchive, "files.pythonhosted.org");
        await download(runtime.lock.redistributable, redistArchive, "download.visualstudio.microsoft.com");
        const tar = path.join(windowsEnvironment().SYSTEMROOT, "System32", "tar.exe");
        const candidate = fs.mkdirSync(path.join(staging, "python"), { recursive: true });
        const packageManager = fs.mkdirSync(path.join(staging, "uv"), { recursive: true });
        run(tar, ["-xf", pythonArchive, "-C", candidate], staging);
        run(tar, ["-xf", uvArchive, "-C", packageManager], staging);
        installRedistributable(tar, redistArchive, candidate, staging, runtime.lock.redistributable);
        installPackages(runtime, candidate, packageManager, requirements, staging);

        // Publish the directory only after every artifact is verified and installed.
        fs.writeFileSync(path.join(candidate, "READY"), runtime.key);
        try {
            fs.renameSync(candidate, runtime.directory);
        } catch (error) {
            if (!isReady(runtime)) {
                throw error;
            }
        }
    } finally {
        // This is the private staging directory returned by mkdtempSync above.
        fs.rmSync(staging, { recursive: true, force: true, maxRetries: 3 });
    }
    return runtime.directory;
}

install().then(directory => console.log(`Actilo Directory dependencies are ready at ${directory}`)).catch(error => {
    console.error(error.message);
    process.exitCode = 1;
});
