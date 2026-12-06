"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");

function sha256(bytes) {
    return createHash("sha256").update(bytes).digest("hex");
}

function runtimePaths(plugin) {
    if (process.platform !== "win32" || process.arch !== "x64" || Number(process.versions.node.split(".")[0]) < 22) {
        throw new Error("Actilo Directory requires Windows x64 and a 64-bit Node.js version 22 or newer.");
    }
    const lock = fs.readFileSync(path.join(plugin, "RUNTIME.json"));
    const key = sha256(lock);
    const parent = path.join(plugin, ".actilo-runtime");
    const directory = path.join(parent, key.slice(0, 32));
    return { lock: JSON.parse(lock), key, parent, directory, python: path.join(directory, "python.exe") };
}

function isReady(runtime) {
    const marker = path.join(runtime.directory, "READY");
    return fs.existsSync(runtime.python) && fs.existsSync(marker) && fs.readFileSync(marker, "utf8") === runtime.key;
}

function windowsEnvironment() {
    // Package management and the MCP server should not inherit API keys or user tool settings.
    const keys = ["SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
        "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
        "COMMONPROGRAMFILES", "USERNAME", "USERDOMAIN", "COMPUTERNAME", "PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS", "OS", "SESSIONNAME"];
    const environment = Object.fromEntries(keys.filter(key => process.env[key]).map(key => [key, process.env[key]]));
    const windows = environment.SYSTEMROOT || "C:\\Windows";
    const system = path.join(windows, "System32");
    return { ...environment, SYSTEMROOT: windows, PATH: [system, windows].join(path.delimiter),
        COMSPEC: path.join(system, "cmd.exe") };
}

module.exports = { isReady, runtimePaths, sha256, windowsEnvironment };
