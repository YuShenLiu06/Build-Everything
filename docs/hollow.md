# 选区挖空与节材估算

挖空是显式的可选工具。输入应是带构建收据的 Java 1.20.1 `scene.litematic`。先验收整份来源，提出一个隔离修改，再通过同一套生存检查后才导出和渲染。失败时原始场景和已有成功输出留在原处，现有异步提交流程会拒绝失败尝试后保留的旧产物。

```sh
python -m tools.hollow out/scene.litematic --estimate --thickness 1
python -m tools.hollow out/scene.litematic -o .build/rock-shell \
  --region 0 0 0 40 30 40 --protect 10 0 10 25 25 25 --thickness 1
```

`--region` 和可重复的 `--protect` 接收包含边界的最小 XYZ、最大 XYZ。留壳以 26 邻接为一格，连斜角也保留。仅整格、全不透明的原版地形石材进入删除候选；已有空气（包括完全封闭的室内）、玻璃、树、雪、楼梯、装饰、选区之外和保护区都是侵蚀的边界。原版检查再次验证实际支撑和更新。扩大保护区可保留设计上的柱芯、地基等。判定来自实际体素及其邻域，与机位无关。

`--estimate` 运行相同生存检查，只写 JSON 到标准输出。实际构建写校验收据、PNG 和两种投影，并将材料估算写到标准错误。估算按方块状态统计移除、替换和净节材。Python 可以使用 `from build_everything.hollow import hollow`，输入 `Verified`，得到新的已校验场景与估算。

`--snow-foundation` 是独立设计约束，默认关闭。它检查每列每段连续的薄雪或完整雪块，只允许以原版普通石头作为新的底垫，原雪保持原状态。必要时可换对应的地形石材或填已知空格；保护区和其他方块阻断补石。报告包含连续段数、列数、缺支撑、缺普通石、与外界空气连通接触的下方位置及实际改动坐标。完整雪块可通过原版校验而保持悬空。薄雪另外受原版承托和随机刻光照条件约束，缺少光照证据时严格校验保持待查。

此实现借鉴了 Axiom 把选区实体保留外壳、把透明和非实体方块纳入考虑的思路。具体 26 邻接侵蚀、内部空腔保护和生存校验由本项目实现。 [Axiom 官方操作文档](https://github.com/Moulberry/AxiomDocumentation/blob/master/src/editor/mainmenubar/operations.md#hollow)

## 复现浮岛薄壳与同剖面

示例从已验收的有内饰 v2 快照出发，保留观测站、树、路及其支撑。源路径可通过 `source` 参数指定，仍需匹配示例内锁定的 v2 场景指纹。默认保留一格壳，并开启普通石雪垫规则。

```sh
python -m build_everything build examples/island.py --site air \
  --size 780 --camera 55 12 1 --clip -42 10 -35 -13 101 31 -o .build/v2-section
python -m build_everything build examples/hollow_island.py --site air \
  --params '{"source":".build/v2-section/scene.litematic"}' \
  --size 780 --camera 55 12 1 --clip -42 10 -35 -13 101 31 -o .build/v3-section
python -m build_everything.observer .build/v3-section/scene.litematic \
  --position -9.5 50.5 -7.5 --yaw 315 --pitch 10 --fov 88 \
  --size 900 --output .build/v3-inside.png
```

两张 `custom.png` 采用相同裁剪与机位。裁剪只影响图片。`v3-inside.png` 的机位在挖空前是石头，挖空后是空气。默认参数把 75,451 格减到 36,646 格，净省 38,805 格。298 个雪方块与其 167 个底部位置保留，48 个原天然底岩换成普通石。39 个雪垫与外界空气相邻，其中 8 个有意换材，外侧仍有原本的承托面。
