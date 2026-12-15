# Local Java 1.20.1 test server

The upstream GDMC-HTTP release matrix lists Java 1.19.2 and 1.20.2 around this target. Build Everything ships a separate loopback adapter compiled against the [Spigot 1.20.1 API](https://hub.spigotmc.org/nexus/service/rest/repository/browse/snapshots/org/spigotmc/spigot-api/1.20.1-R0.1-SNAPSHOT/). The [upstream GDMC-HTTP release matrix](https://github.com/Niels-NTG/gdmc_http_interface#readme) lists its compatible versions.

## Build and connect

Run `server/bridge/build.sh` with JDK 17+ to build `.build/server-bridge/BuildEverythingBridge.jar`. The script downloads a pinned and SHA-256-checked Spigot API from the official repository. The plugin JAR contains only adapter classes and its descriptor.

Use a separate disposable Minecraft Java **1.20.1** Spigot or Paper test server. The stable verifier needs JDK 21 on the server process's PATH. Set `server-ip=127.0.0.1` in its `server.properties`. The plugin checks this setting before opening its listener. The plugin has its own listener on `127.0.0.1:9000`. Copy the built JAR into the test server's `plugins/` directory after you have set up the server yourself. Configure the server process with these variables and give the CLI the same token.

| Variable | Value |
| --- | --- |
| `BE_STABLE_ROOT` | Absolute path to the stable Build Everything checkout maintained by the server operator. |
| `BE_PYTHON` | Absolute path to the stable Python executable with the project dependencies. |
| `BE_SERVER` | Absolute path to the original Mojang Java 1.20.1 server bundle, if absent from the stable installation cache. |
| `BE_BRIDGE_WORLD` | Exact name of the disposable Overworld. |
| `BE_BRIDGE_TOKEN` | A dedicated local token with 24–128 letters, digits, underscores or hyphens. For example, generate one with `openssl rand -hex 24`. |
| `BE_BRIDGE_PORT` | Optional port override for the adapter listener. |

Load all chunks covering the intended air site. Leave the placement box and its margin free of entities. Build with strict air-site validation, then run the explicit submission and status commands.

```sh
python -m build_everything read --port 9000 0 100 0 2 102 2
python -m build_everything submit out/scene.litematic --port 9000 --offset 0 100 0
python -m build_everything status JOB_FROM_SUBMIT
```

The offset is added to the scene's coordinates. Select a site that keeps the full scene and margin within the Overworld height and world border. A request can inspect up to 1,000,000 padded cells and place up to 150,000 blocks. Region reads are limited to 32,768 cells per request.

## Placement and readback

The CLI audits the active strict projection and re-runs the local survival check before queuing. The detached worker repeats both checks. It rechecks the current-build receipt immediately before asking the adapter to place. Use the active output path, such as `out/scene.litematic`, so older generations can be rejected. Keep the token with the operator. Do not provide it to experiment checkouts or processes. Point `BE_STABLE_ROOT` and `BE_PYTHON` to operator-controlled paths that experiment code cannot modify.

Even a caller holding the token must pass the stable server-side verifier. The adapter sends its parsed coordinates and complete block states to the configured stable Python over stdin before scheduling any world write. Missing evidence, timeouts, and rule failures block placement. The version handshake reports protocol 2.

The adapter preflight and writes run in one server-thread task. It checks bounds and loaded chunks and reads every block in the full box, including interior air and at least three cells outside each face. It blocks placement if it cannot resolve any part of the region or if it sees any block state other than `minecraft:air` or nearby entities. It checks each target again just before setting its state and enables game physics. Server-side coordinates appear under `diagnostic` on rejected jobs. The summary counts all occupied cells and reports the first 32.

After 40 server ticks the worker reads every cell in the box and margin, including block properties and expected air. `verified` means exact readback at that time. A job may surface a partial write after a server error, timeout, unexpected physics, or readback failure. Inspect the disposable world before retrying. There is no automatic retry or rollback.

Run `server/bridge/build.sh .build/server-bridge --check` to compile the adapter and test its preflight and placement code with a simulated Bukkit world. Supply the stable verifier environment to exercise the actual subprocess admission too. The Python queue, loopback HTTP protocol, and full readback were also exercised against a simulated world. Running the adapter inside Spigot/Paper, joining with a Minecraft client, and observing live physics remain to be verified. The 40-tick window is an observation window. It does not extend the local survival validator's evidence to later random ticks, other site geometries, or other plugins.
