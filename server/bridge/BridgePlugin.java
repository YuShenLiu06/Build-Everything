package buildeverything;

import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.bukkit.Bukkit;
import org.bukkit.Location;
import org.bukkit.World;
import org.bukkit.block.Block;
import org.bukkit.block.data.BlockData;
import org.bukkit.plugin.java.JavaPlugin;
import org.bukkit.util.BoundingBox;

public final class BridgePlugin extends JavaPlugin {
    private static final String VERSION = "1.20.1";
    private static final String AIR = "minecraft:air";
    private static final int MARGIN = 3;
    private static final int MAX_EVIDENCE = 65536;
    private static final int TICKS = 40;
    private static final int MAX_BODY = 16 * 1024 * 1024;
    private static final int MAX_CELLS = 1_000_000;
    private static final int MAX_WRITES = 150_000;
    private static final Gson JSON = new Gson();
    private HttpServer http;
    private ExecutorService executor;
    private byte[] authorization;
    private String worldName;
    private Path stableRoot;
    private Path stablePython;

    @Override public void onEnable() {
        String token = System.getenv().getOrDefault("BE_BRIDGE_TOKEN", "");
        worldName = System.getenv().getOrDefault("BE_BRIDGE_WORLD", "");
        try {
            if (!Bukkit.getBukkitVersion().startsWith(VERSION + "-")) {
                throw new IllegalStateException("Minecraft Java " + VERSION + " required");
            }
            if (!"127.0.0.1".equals(Bukkit.getIp())) {
                throw new IllegalStateException("The test server must set server-ip=127.0.0.1");
            }
            if (!token.matches("[A-Za-z0-9_-]{24,128}") || worldName.isBlank()) {
                throw new IllegalStateException("Set BE_BRIDGE_WORLD and a 24+ character BE_BRIDGE_TOKEN");
            }
            stableRoot = requiredPath("BE_STABLE_ROOT");
            stablePython = requiredPath("BE_PYTHON");
            if (!Files.isRegularFile(stableRoot.resolve("build_everything/landing.py"))
                    || !Files.isExecutable(stablePython) || !Files.isRegularFile(stablePython)) {
                throw new IllegalStateException("Set the stable checkout and its Python executable");
            }
            authorization = bytes("Bearer " + token);
            int port = Integer.parseInt(System.getenv().getOrDefault("BE_BRIDGE_PORT", "9000"));
            if (port < 1 || port > 65535) throw new IllegalArgumentException("Invalid bridge port");
            http = HttpServer.create(new InetSocketAddress("127.0.0.1", port), 8);
            executor = Executors.newSingleThreadExecutor();
            http.setExecutor(executor);
            http.createContext("/", this::handle);
            http.start();
            getLogger().info("Bridge listening on 127.0.0.1:" + port + " for world " + worldName);
        } catch (Exception e) {
            getLogger().severe("Bridge disabled: " + e.getMessage());
            getServer().getPluginManager().disablePlugin(this);
        }
    }

    @Override public void onDisable() {
        if (http != null) http.stop(0);
        if (executor != null) executor.shutdownNow();
    }

    private static Path requiredPath(String variable) {
        Path path = Path.of(System.getenv().getOrDefault(variable, "")).normalize();
        if (!path.isAbsolute()) throw new IllegalStateException(variable + " must be an absolute path");
        return path;
    }

    private void handle(HttpExchange exchange) throws IOException {
        try {
            String auth = exchange.getRequestHeaders().getFirst("Authorization");
            if (exchange.getRequestHeaders().containsKey("Origin") || auth == null
                    || !MessageDigest.isEqual(authorization, bytes(auth))) {
                reply(exchange, 403, Map.of("reason", "Local bridge token required"));
                return;
            }
            String route = exchange.getRequestMethod() + " " + exchange.getRequestURI().getPath();
            switch (route) {
                case "GET /version" -> reply(exchange, 200, Map.of(
                        "minecraft", VERSION, "protocol", 2, "padding", MARGIN));
                case "GET /blocks" -> {
                    Box box = readBox(exchange.getRequestURI().getRawQuery());
                    reply(exchange, 200, call(() -> read(box)));
                }
                case "POST /place" -> {
                    if (!"application/json".equals(exchange.getRequestHeaders().getFirst("Content-Type"))) {
                        throw new IllegalArgumentException("Expected application/json");
                    }
                    byte[] body = exchange.getRequestBody().readNBytes(MAX_BODY + 1);
                    if (body.length > MAX_BODY) throw new IllegalArgumentException("Placement body too large");
                    Placement placement = parsePlacement(JsonParser.parseString(
                            new String(body, StandardCharsets.UTF_8)).getAsJsonObject());
                    Map<String, Object> rejection = stableRejection(
                            stableRoot, stablePython, placement);
                    reply(exchange, 200, rejection == null ? placeOnTick(placement) : blocked(rejection));
                }
                default -> reply(exchange, 404, Map.of("reason", "Unknown bridge route"));
            }
        } catch (IllegalArgumentException | IllegalStateException | com.google.gson.JsonParseException e) {
            reply(exchange, 400, Map.of("reason", String.valueOf(e.getMessage())));
        } catch (Exception e) {
            getLogger().warning("Bridge operation failed: " + e);
            reply(exchange, 503, Map.of(
                    "reason", "Server operation interrupted. Inspect the temporary world before retrying."));
        } finally {
            exchange.close();
        }
    }

    private static byte[] bytes(String text) {
        return text.getBytes(StandardCharsets.UTF_8);
    }

    private static void reply(HttpExchange exchange, int status, Object value) throws IOException {
        byte[] body = bytes(JSON.toJson(value));
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, body.length);
        exchange.getResponseBody().write(body);
    }

    private <T> T call(Callable<T> action) throws Exception {
        return Bukkit.getScheduler().callSyncMethod(this, action).get();
    }

    private record Pos(int x, int y, int z) {
        List<Integer> values() { return List.of(x, y, z); }
    }

    private record Box(Pos low, Pos high) {
        boolean contains(Pos p) {
            return p.x >= low.x && p.x <= high.x && p.y >= low.y && p.y <= high.y
                    && p.z >= low.z && p.z <= high.z;
        }

        int volume() {
            long x = (long) high.x - low.x + 1;
            long y = (long) high.y - low.y + 1;
            long z = (long) high.z - low.z + 1;
            if (Math.min(x, Math.min(y, z)) < 1 || Math.max(x, Math.max(y, z)) > MAX_CELLS
                    || x * y * z > MAX_CELLS) {
                throw new IllegalArgumentException("Region has invalid dimensions or exceeds " + MAX_CELLS + " cells");
            }
            return (int) (x * y * z);
        }

        Box margin() {
            return new Box(new Pos(Math.subtractExact(low.x, MARGIN), Math.subtractExact(low.y, MARGIN),
                    Math.subtractExact(low.z, MARGIN)),
                    new Pos(Math.addExact(high.x, MARGIN), Math.addExact(high.y, MARGIN),
                    Math.addExact(high.z, MARGIN)));
        }

        BoundingBox entityBounds() {
            return new BoundingBox(low.x, low.y, low.z, high.x + 1, high.y + 1, high.z + 1);
        }

        void visit(CellConsumer consumer) {
            for (int x = low.x; x <= high.x; x++) {
                for (int y = low.y; y <= high.y; y++) {
                    for (int z = low.z; z <= high.z; z++) consumer.accept(new Pos(x, y, z));
                }
            }
        }
    }

    private interface CellConsumer { void accept(Pos pos); }
    private record Placement(Box target, Box padded, Map<Pos, String> cells) {}

    private static int integer(JsonElement value) {
        if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isNumber()) {
            throw new IllegalArgumentException("Expected integer coordinate");
        }
        return Integer.parseInt(value.getAsString());
    }

    private static Pos position(JsonArray row) {
        return new Pos(integer(row.get(0)), integer(row.get(1)), integer(row.get(2)));
    }

    private static Placement parsePlacement(JsonObject input) {
        Box target = new Box(position(input.getAsJsonArray("low")), position(input.getAsJsonArray("high")));
        target.volume();
        Box padded = target.margin();
        padded.volume();
        JsonArray rows = input.getAsJsonArray("cells");
        if (rows.isEmpty() || rows.size() > MAX_WRITES) {
            throw new IllegalArgumentException("Placement requires 1.." + MAX_WRITES + " non-air cells");
        }
        Map<Pos, String> cells = new LinkedHashMap<>();
        for (JsonElement value : rows) {
            JsonArray row = value.getAsJsonArray();
            if (row.size() != 4 || !row.get(3).isJsonPrimitive()
                    || !row.get(3).getAsJsonPrimitive().isString()) {
                throw new IllegalArgumentException("Expected [x,y,z,block]");
            }
            Pos pos = position(row);
            String state = row.get(3).getAsString();
            if (!target.contains(pos) || state.length() > 512 || !state.startsWith("minecraft:")
                    || AIR.equals(state) || cells.putIfAbsent(pos, state) != null) {
                throw new IllegalArgumentException("Invalid block row at " + pos);
            }
        }
        return new Placement(target, padded, cells);
    }

    private static Map<String, Object> stableRejection(Path root, Path python, Placement placement) {
        List<List<Object>> rows = new ArrayList<>(placement.cells.size());
        placement.cells.forEach((p, raw) -> rows.add(List.of(p.x, p.y, p.z, raw)));
        Map<String, Object> evidenceRequest = Map.of("minecraft", VERSION,
                "low", placement.target.low.values(), "high", placement.target.high.values(), "cells", rows);
        Path input = null;
        Path output = null;
        Process process = null;
        try {
            input = Files.createTempFile("be-landing-", ".json");
            output = Files.createTempFile("be-evidence-", ".json");
            Files.writeString(input, JSON.toJson(evidenceRequest));
            ProcessBuilder command = new ProcessBuilder(python.toString(), "-I", "-s", "-X", "utf8", "-c",
                    "import sys; sys.path.insert(0, sys.argv[1]); "
                    + "from build_everything.landing import main; raise SystemExit(main())", root.toString())
                    .directory(root.toFile())
                    .redirectInput(input.toFile())
                    .redirectOutput(output.toFile())
                    .redirectError(ProcessBuilder.Redirect.DISCARD);
            command.environment().remove("BE_BRIDGE_TOKEN");
            process = command.start();
            if (!process.waitFor(20, TimeUnit.SECONDS)) {
                return problem("stable_verifier_timeout", "Check the stable verifier runtime and retry");
            }
            if (Files.size(output) > MAX_EVIDENCE) {
                return problem("stable_evidence_too_large", "Inspect the stable verifier output");
            }
            JsonObject evidence = JsonParser.parseString(Files.readString(output)).getAsJsonObject();
            if (process.exitValue() == 0 && evidence.has("approved")
                    && evidence.get("approved").isJsonPrimitive()
                    && evidence.get("approved").getAsJsonPrimitive().isBoolean()
                    && evidence.get("approved").getAsBoolean()
                    && ("Java " + VERSION).equals(evidence.get("version").getAsString())
                    && integer(evidence.get("blocks")) == rows.size()) {
                return null;
            }
            return Map.of("rule", "stable_verifier_rejected", "evidence", evidence,
                    "retry", "Repair the reported scene in the trusted checkout and resubmit");
        } catch (IOException | RuntimeException e) {
            return problem("stable_evidence_unavailable", "Check BE_PYTHON, BE_STABLE_ROOT, JDK and official server data");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return problem("stable_verifier_interrupted", "Retry with the isolated test server running");
        } finally {
            if (process != null && process.isAlive()) {
                process.descendants().forEach(ProcessHandle::destroyForcibly);
                process.destroyForcibly();
            }
            deleteTemp(input);
            deleteTemp(output);
        }
    }

    private static void deleteTemp(Path path) {
        if (path != null) {
            try {
                Files.deleteIfExists(path);
            } catch (IOException ignored) {
                path.toFile().deleteOnExit();
            }
        }
    }

    private static Box readBox(String query) {
        Map<String, Integer> values = new HashMap<>();
        if (query == null) throw new IllegalArgumentException("Missing region query");
        for (String param : query.split("&")) {
            String[] pair = URLDecoder.decode(param, StandardCharsets.UTF_8).split("=", 2);
            if (pair.length != 2 || values.putIfAbsent(pair[0], Integer.parseInt(pair[1])) != null) {
                throw new IllegalArgumentException("Invalid region query");
            }
        }
        if (!values.keySet().equals(java.util.Set.of("x", "y", "z", "dx", "dy", "dz"))) {
            throw new IllegalArgumentException("Expected x,y,z,dx,dy,dz");
        }
        Pos low = new Pos(values.get("x"), values.get("y"), values.get("z"));
        Pos high = new Pos(Math.addExact(low.x, values.get("dx") - 1),
                Math.addExact(low.y, values.get("dy") - 1), Math.addExact(low.z, values.get("dz") - 1));
        Box box = new Box(low, high);
        if (box.volume() > 32768) throw new IllegalArgumentException("Maximum read is 32768 cells");
        return box;
    }

    private World world() {
        World world = Bukkit.getWorld(worldName);
        return world != null && world.getEnvironment() == World.Environment.NORMAL ? world : null;
    }

    private static Map<String, Object> regionProblem(World world, Box box) {
        if (world == null) return problem("unknown_world", "Configured Overworld is not available");
        if (box.low.y < world.getMinHeight() || box.high.y >= world.getMaxHeight()
                || box.low.x <= -30000000 || box.low.z <= -30000000
                || box.high.x >= 30000000 || box.high.z >= 30000000
                || !world.getWorldBorder().isInside(new Location(world, box.low.x + .5, box.low.y, box.low.z + .5))
                || !world.getWorldBorder().isInside(new Location(world, box.high.x + .5, box.high.y, box.high.z + .5))) {
            return problem("world_bounds", "Move the target and margin inside the world border and build height");
        }
        for (int x = box.low.x >> 4; x <= box.high.x >> 4; x++) {
            for (int z = box.low.z >> 4; z <= box.high.z >> 4; z++) {
                if (!world.isChunkLoaded(x, z)) {
                    return Map.of("rule", "unloaded_chunk", "chunk", List.of(x, z),
                            "retry", "Load that chunk in the isolated world, then retry");
                }
            }
        }
        return null;
    }

    private static Map<String, Object> problem(String rule, String retry) {
        return Map.of("rule", rule, "retry", retry);
    }

    private static Block block(World world, Pos p) {
        return world.getBlockAt(p.x, p.y, p.z);
    }

    private Object read(Box box) {
        World world = world();
        Map<String, Object> unknown = regionProblem(world, box);
        if (unknown != null) return unknown;
        List<List<Object>> rows = new ArrayList<>(box.volume());
        box.visit(p -> rows.add(List.of(p.x, p.y, p.z, block(world, p).getBlockData().getAsString())));
        return rows;
    }

    private Map<String, Object> placeOnTick(Placement placement) throws Exception {
        CompletableFuture<Map<String, Object>> result = new CompletableFuture<>();
        Bukkit.getScheduler().runTask(this, () -> {
            try {
                Map<String, Object> outcome = place(world(), placement);
                if ("placed".equals(outcome.get("phase"))) {
                    Bukkit.getScheduler().runTaskLater(this, () -> result.complete(outcome), TICKS);
                } else {
                    result.complete(outcome);
                }
            } catch (RuntimeException e) {
                result.completeExceptionally(e);
            }
        });
        return result.get();
    }

    private static Map<String, Object> blocked(Map<String, Object> reason) {
        return Map.of("phase", "blocked", "written", 0, "diagnostic", reason);
    }

    private static Map<String, Object> place(World world, Placement placement) {
        Box box = placement.padded();
        Map<String, Object> unknown = regionProblem(world, box);
        if (unknown != null) return blocked(unknown);
        Map<Pos, BlockData> cells = new LinkedHashMap<>();
        for (Map.Entry<Pos, String> entry : placement.cells().entrySet()) {
            try {
                BlockData data = Bukkit.createBlockData(entry.getValue());
                if (data.getMaterial().isAir()) throw new IllegalArgumentException("Air placement");
                cells.put(entry.getKey(), data);
            } catch (IllegalArgumentException e) {
                return blocked(Map.of("rule", "invalid_block_data", "position", entry.getKey().values(),
                        "actual", entry.getValue(), "retry", "Rebuild for Minecraft Java " + VERSION));
            }
        }
        List<Map<String, Object>> occupied = new ArrayList<>();
        int[] count = {0};
        box.visit(p -> {
            String actual = block(world, p).getBlockData().getAsString();
            if (!AIR.equals(actual)) {
                count[0]++;
                if (occupied.size() < 32) {
                    occupied.add(Map.of("position", p.values(), "expected", AIR, "actual", actual));
                }
            }
        });
        if (count[0] > 0) {
            return blocked(Map.of("rule", "occupied_target", "count", count[0], "samples", occupied,
                    "inspected", box.volume(), "retry", "Choose a new site with an empty three-block margin"));
        }
        if (!world.getNearbyEntities(box.entityBounds()).isEmpty()) {
            return blocked(problem("occupied_entities", "Choose a site without entities in the target or margin"));
        }
        int written = 0;
        for (Map.Entry<Pos, BlockData> entry : cells.entrySet()) {
            Block target = block(world, entry.getKey());
            String actual = target.getBlockData().getAsString();
            if (!AIR.equals(actual)) {
                return Map.of("phase", "failed", "written", written, "diagnostic", Map.of(
                        "rule", "target_changed_during_physics", "position", entry.getKey().values(),
                        "expected", AIR, "actual", actual,
                        "retry", "Inspect the partial placement before using a fresh site"));
            }
            target.setBlockData(entry.getValue(), true);
            written++;
        }
        return Map.of("phase", "placed", "written", written,
                "inspected", box.volume(), "settled_ticks", TICKS);
    }
}
