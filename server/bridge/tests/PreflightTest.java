import buildeverything.BridgePlugin;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.BiFunction;
import java.util.logging.Logger;
import org.bukkit.Bukkit;
import org.bukkit.Material;
import org.bukkit.Server;
import org.bukkit.World;
import org.bukkit.WorldBorder;
import org.bukkit.block.Block;
import org.bukkit.block.data.BlockData;

class PreflightTest {
    static final Map<List<Object>, String> state = new HashMap<>();
    static boolean loaded = true;
    static int writes = 0, reads = 0;
    static final String AIR = "minecraft:air";

    static <T> T fake(Class<T> type, BiFunction<String, Object[], Object> handler) {
        return type.cast(Proxy.newProxyInstance(type.getClassLoader(), new Class<?>[]{type},
                (proxy, method, args) -> handler.apply(method.getName(), args)));
    }

    static BlockData data(String state) {
        return fake(BlockData.class, (m, a) -> switch (m) {
            case "getAsString" -> state;
            case "getMaterial" -> AIR.equals(state) ? Material.AIR : Material.STONE;
            default -> throw new AssertionError(m);
        });
    }

    static Block block(List<Object> pos) {
        return fake(Block.class, (m, a) -> switch (m) {
            case "getBlockData" -> {
                reads++;
                yield data(state.getOrDefault(pos, AIR));
            }
            case "setBlockData" -> {
                if (!(boolean) a[1]) throw new AssertionError("physics disabled");
                writes++;
                state.put(pos, ((BlockData) a[0]).getAsString());
                yield null;
            }
            default -> throw new AssertionError(m);
        });
    }

    static void expect(boolean yes) {
        if (!yes) throw new AssertionError("Unexpected preflight result");
    }

    public static void main(String[] args) throws Exception {
        Bukkit.setServer(fake(Server.class, (m, a) -> switch (m) {
            case "getLogger" -> Logger.getAnonymousLogger();
            case "getName" -> "MockSpigot";
            case "getVersion", "getBukkitVersion" -> "1.20.1-R0.1-SNAPSHOT";
            case "createBlockData" -> data((String) a[0]);
            default -> throw new AssertionError(m);
        }));
        World world = fake(World.class, (m, a) -> switch (m) {
            case "getMinHeight" -> -64;
            case "getMaxHeight" -> 320;
            case "getWorldBorder" -> fake(WorldBorder.class, (_m, _a) -> true);
            case "isChunkLoaded" -> loaded;
            case "getBlockAt" -> block(List.of(a));
            case "getNearbyEntities" -> List.of();
            default -> throw new AssertionError(m);
        });
        Class<?> plugin = BridgePlugin.class;
        Method parse = plugin.getDeclaredMethod("parsePlacement", JsonObject.class);
        parse.setAccessible(true);
        Object placement = parse.invoke(null, JsonParser.parseString("""
                {"low":[0,64,0],"high":[0,64,0],"cells":[[0,64,0,"minecraft:stone"]]}
                """).getAsJsonObject());
        Method place = plugin.getDeclaredMethod("place", World.class, placement.getClass());
        place.setAccessible(true);
        state.put(List.of(-3, 61, -3), "minecraft:glass");
        expect(((Map<?, ?>) place.invoke(null, world, placement)).get("phase").equals("blocked"));
        expect(writes == 0 && reads == 343 && state.size() == 1);
        reads = 0;
        loaded = false;
        expect(((Map<?, ?>) place.invoke(null, world, placement)).get("phase").equals("blocked"));
        expect(writes == 0 && reads == 0);
        loaded = true;
        state.clear();
        Map<?, ?> report = (Map<?, ?>) place.invoke(null, world, placement);
        expect(report.get("phase").equals("placed") && report.get("inspected").equals(343));
        expect(reads == 344 && writes == 1 && state.get(List.of(0, 64, 0)).equals("minecraft:stone"));
        if (System.getenv("BE_STABLE_ROOT") != null && System.getenv("BE_PYTHON") != null) {
            Method audit = plugin.getDeclaredMethod("stableRejection", Path.class, Path.class, placement.getClass());
            audit.setAccessible(true);
            Path root = Path.of(System.getenv("BE_STABLE_ROOT"));
            Path python = Path.of(System.getenv("BE_PYTHON"));
            expect(audit.invoke(null, root, python, placement) == null);
            Object bedrock = parse.invoke(null, JsonParser.parseString("""
                    {"low":[0,64,0],"high":[0,64,0],"cells":[[0,64,0,"minecraft:bedrock"]]}
                    """).getAsJsonObject());
            Map<?, ?> rejection = (Map<?, ?>) audit.invoke(null, root, python, bedrock);
            expect(rejection.get("rule").equals("stable_verifier_rejected")
                    && rejection.get("evidence").toString().contains("unavailable"));
            expect(((Map<?, ?>) audit.invoke(null, root, python.resolveSibling("absent-python"), placement))
                    .get("rule").equals("stable_evidence_unavailable"));
            System.out.println("Java ProcessBuilder verified stone, blocked bedrock and failed closed without Python.");
        }
        System.out.println("Compiled plugin logic blocked occupied three-block margin and unloaded chunks; verified full scan before one occupied-safe placement with physics enabled (mock Bukkit).");
    }
}
