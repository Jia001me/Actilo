"use strict";

const path = require("node:path");
const { spawn } = require("node:child_process");
const { isReady, runtimePaths, windowsEnvironment } = require("./runtime.cjs");

try {
    const runtime = runtimePaths(path.dirname(__dirname));
    if (!isReady(runtime)) {
        throw new Error("Actilo Directory dependencies are missing. Run node install-runtime.cjs in this plugin folder, then reconnect Claude.");
    }
    // Inherit raw stdio so JSON-RPC and image data travel directly between Claude and Python.
    const child = spawn(runtime.python, ["-I", "-B", path.join(__dirname, "entry.py"), "serve", "--profile", "ui-core"],
        { cwd: __dirname, env: windowsEnvironment(), stdio: "inherit", windowsHide: true });
    child.on("error", error => {
        console.error(error.message);
        process.exitCode = 1;
    });
    child.on("exit", code => { process.exitCode = code ?? 1; });
} catch (error) {
    console.error(error.message);
    process.exitCode = 1;
}
