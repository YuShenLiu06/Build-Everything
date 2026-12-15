# Java 1.20.1 生存校验

Build Everything 的建模提交、所有预览、投影导出和入服共用严格校验。先检查方块类型、坐标、完整 ID 和实际合法的属性组合，再检查声明场地中的生存条件。只有「可达」进入这些入口。「违规」有明确反证，「待查」表示证据不足，两者均阻断。默认场地是 `unknown`，边界之外没有邻域数据。独立浮空设计可明确传 `--site air`，表示场景外按空气检查。入服适配器还会核验真实目标范围及周围三格，详见 [独立测试服](bridge.md)。

## 证据与范围

注册表取自 Minecraft Java 1.20.1，`DataVersion=3465`。运行时用 JDK 21 加载校验过 SHA-1 的 Mojang 服务端包和其中的 tags。适配器直接调用原版 `canSurvive`、`updateShape` 和 `FallingBlock.isFree`，并调用草方块覆盖、叶距相关的原版方法。它为这些查询提供场景内方块和声明的边界条件。完整服务器的光照、天气、流体、电路时序和随机刻没有在这个局部适配器中运行。需要这些证据的状态会报告待查。原版程序和资产由 `setup` 本地获取。 [Mojang 1.20.1 服务端](https://piston-data.mojang.com/v1/objects/84194a2f286ef7c14ed7ce0090dba59902951553/server.jar) · [官方映射](https://piston-data.mojang.com/v1/objects/0b4dba049482496c507b2387a73a913230ebbd76/server.txt)

本版统一登记 1,003 个 ID 和 24,135 个方块状态。静态分类中的 7,023 个候选状态仍需通过实际场景检查，8 种雪层状态有专项诊断。获取途径、环境变化和多步放置时序仍有覆盖边界。使用 `python -m build_everything coverage` 查看当前版本的完整分布。

| 场景 | 校验行为 |
| --- | --- |
| 草、虞美人、蒲公英等 | 下方空气或不合格基底会触发原版承托诊断。原版标签或方块规则允许的其他基底同样参与检查。 |
| 泥土与草方块 | 已知邻域内存在可传播草方块时，按待查处理受随机刻和环境影响的潜在变化。被遮盖的草方块按原版覆盖逻辑检查。 |
| 薄雪层与完整雪块 | 无承托的薄雪在原版邻居更新后变为空气；有承托的薄雪仍需要方块光照证据。完整雪块许可悬浮。见 [四例原版对照](snow.md)。 |
| TNT 与红石 | 相邻红石块直接给 TNT 供电时报告违规和相邻坐标。TNT 或未完成时序验证的电路状态按待查。静态红石块仍接受状态与邻域检查。 |

## 定位与重试

```sh
python -m build_everything setup
python -m build_everything build examples/island.py --site air -o .build/island
python -m build_everything check .build/island/scene.litematic --site air --report .build/findings.json
```

构建失败以非零退出码返回，JSON 指明报告路径与重试入口。报告含方块坐标、实际方块及属性、相关邻居、触发规则、期望、原因和建议修复。构建失败的报告在输出旁的 `<out>.runs/`，审计失败写到 `--report`（默认 `findings.json`）。修正设计代码后重跑同一构建命令。成功记录仍可查看，失败后提交入口会拒绝把上一版产物当当前构建发送。
