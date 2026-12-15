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
