# Java 1.20.1 snow

| State | Air immediately below | Full stone block immediately below |
| --- | --- | --- |
| `minecraft:snow[layers=1]` | Vanilla `canSurvive` returns false. The actual downward neighbor update returns `minecraft:air`. Strict verdict is invalid. | Vanilla support and neighbor updates pass. Strict verdict remains unknown because local block light is unavailable. |
| `minecraft:snow_block` | Vanilla support and neighbor updates pass. Strict verdict is reachable for this isolated fixture. | Vanilla support and neighbor updates pass. Strict verdict is reachable for this isolated fixture. |

The official 1.20.1 runtime registers the layer as `SnowLayerBlock` with random ticking enabled. This class checks the lower block against vanilla support tags and geometries. Its `randomTick` removes the layer when **block light is greater than 11** at its position. Skylight is a separate channel. The checker uses the original support and neighbor-update methods but lacks a light engine or light evidence input. Supported layers therefore remain fail-closed; for strict delivery, a full snow block is an alternative. The runtime registers `snow_block` as a normal `Block` without random ticking. It has no special snow-layer support or melt rule.

Run `python -m unittest discover -s tests -p test_snow.py -v` with the project's verified Mojang server bundle configured. This runs four fixture cases in the Java checker and requires no server or saved world. A bytecode audit verified the melt threshold; the test does not run random ticks or the Minecraft lighting engine.

Sources [Mojang server bundle](https://piston-data.mojang.com/v1/objects/84194a2f286ef7c14ed7ce0090dba59902951553/server.jar) and [official 1.20.1 mappings](https://piston-data.mojang.com/v1/objects/0b4dba049482496c507b2387a73a913230ebbd76/server.txt).
