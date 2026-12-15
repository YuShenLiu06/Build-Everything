# Build Everything

给 AI 一句描述或一张参考图，让它用 Python 设计 **Minecraft Java 1.20.1** 建筑。AI 可以看渲染图、读校验报告、改代码，再从同一份方块场景导出 Litematica 投影。

[快速开始](#快速开始) · [AI 技能](.agents/skills/build-everything/SKILL.md) · [山阵号](#山阵号) · [浮岛钟楼](#浮岛钟楼) · [实时观察](#打开实时观察器)

## 山阵号

![山阵号全舰斜后方视角，黑金环形舰体托起中央教堂，蓝色尾焰向左延伸](assets/readme/phalanx.webp)

**1,012,884 个方块 · 379 × 250 × 491 格**（X、Y、Z，含尾焰）

AI 从一张《战锤 40,000》山阵号（Phalanx）的参考图出发，用 Python 生成环形舰体，并补全[舰底](assets/readme/phalanx-keel.webp)与教堂内部。舰尾两侧各有 8 台推进器，16 道尾焰都由方块搭成。星空与辉光是展示图的渲染效果。

<p align="center">
  <img src="assets/readme/phalanx-basilica.webp" width="49%" alt="舰顶教堂入口，红毯通向金色圆窗下的拱门">
  <img src="assets/readme/phalanx-nave.webp" width="49%" alt="教堂主厅，红毯穿过两列灯柱，尽头是黑金拳徽">
</p>

**从入口到主厅** · 沿左图的红毯穿过拱门，就能看到右图中吊灯下的黑金拳徽。两张图均由 Rust 透视相机渲染。

写入 Java 1.20.1 离线存档时，整舰上移 64 格。用 Python 和原版 Java 编解码器分别读回 **534 个区块**，按这一偏移与投影逐格核对，方块位置和状态均为 **零差异**。

## 打开实时观察器

用 **`view`** 进入建筑、穿墙飞行或回看改动。Rust 生成场景网格，浏览器通过 WebGL2 在本机 GPU 上绘制，移动时无需请求新画面。山阵号在此仅作展示。要自己试飞，可以按[快速开始](#快速开始)生成浮岛钟楼，再运行以下命令。

```sh
python -m build_everything view --history out.runs --open
```

只有带构建收据的单版投影时，改用 `python -m build_everything view out/scene.litematic --open`。需要无头截图时用 [Rust 相机](docs/observer.md)。用 `python -m build_everything info view` 查看如何打开 Mac 原生窗口。

## 浮岛钟楼

<p align="center">
  <img src="assets/readme/island-v3.png" width="600" alt="雪岭下的浮岛钟楼，铜绿屋顶、金色钟面与深板岩岛底">
</p>

**浮岛钟楼 v3** · Rust 无头渲染，水平转角 45°、俯角 30°。在独立的 Java 1.20.1 测试世界用原版结构模板放置后，读回的 **36,646 个非空气方块**与投影逐格比对，坐标和状态差异为 **0**。

<p align="center">
  <img src="assets/readme/clockwork-hall.png" width="520" alt="钟机厅里的铜齿轮、金色轮轴、悬链摆锤和木制回廊">
</p>

**室内透视** · AI 在 v2 的空气格中选取机位，Rust 相机从大厅拍向齿轮。v3 保留了这套内饰。[查看取景方法](docs/interior.md)

![WebGL 观察器用绿色、红色和黄色轮廓标出钟机厅相对空厅的逐格变化](assets/readme/changes-v2.png)

**按 H 看改动** · 从 v1 空厅到 v2 钟机厅，绿色 `+` 新增 260 格，红色 `−` 标出删除的 4 格，黄色 `~` 标出替换的 58 格。再按一次隐藏轮廓。

![同一剖面，左侧为 v2 实心山体，右侧为 v3 保留一格岩壳的山体](assets/readme/terrain-section.png)

**同机位剖切** · 左侧 v2 共 75,451 格。右侧 v3 只挖山体与岛体，保留建筑、地表和支撑，净省 **38,805 格（51.4%）**。[查看选区与保护规则](docs/hollow.md)

浮岛图片来自 Rust 离线渲染器和 WebGL 观察器。实服核验依据是存档中的方块数据。

## 三项设计原则

### 写自己的工具

模型负责理解意图和编写可信脚本。项目提供笔刷、蒙版、分轴噪声、渐变和调色板，也允许模型从零写函数、类或可复用模块。建筑风格由创作者决定，[美学引导](.agents/skills/build-everything/references/architecture-advice.md) 按需阅读。

例如，把一段拱券写成函数，连续调用时让相邻拱门共用立柱。将下面的代码保存为 `arch.py`，环境准备好后执行 `python -m build_everything build arch.py --site air`。

```python
from build_everything import Scene

def arch(s, x):
    for dx in (-2, 2):
        s.box((x + dx, 0, 0), (x + dx, 3, 0), "stone_bricks")
    s.box((x - 2, 4, 0), (x + 2, 4, 0), "polished_andesite")
    for dx in (-1, 1):
        s.put((x + dx, 3, 0), "stone_bricks")

def build(count=3):
    scene = Scene()
    for i in range(count):
        arch(scene, i * 4)
    return scene
```

入口只需提供返回 `Scene` 的 `build(**params)`。用 `python -m build_everything info` 发现工具，追加 `brush` 或 `--block oak_stairs` 查询参数和方块状态。项目没有内置图像生成建筑的模型，也不依赖 Axiom。

### 在渲染和导出前强制校验

写入时检查类型、坐标、目标版本的方块 ID、属性名和值。遇到不存在的方块直接报错，绝不用占位方块替代。一次编辑可同时搭好门、床及其支撑。提交时再检查多格占位、材料可得性、承托、重力和邻居更新，包括移除支撑后受影响的方块。

例如，薄雪层下方为空气会报支撑错误，完整雪块可以悬空。已知违规或证据不足都会阻止新预览、网格和投影生成。上次成功版本保留。可按错误输出中的 `report_path` 查看场景坐标、原因和修复建议，修改脚本重跑。

在 Python 中，`scene.commit(site="air")` 成功后返回 `Verified`，`verified.edit()` 开启独立编辑。公共渲染与导出只接受通过检查的内容。注册表包含 1,003 个方块 ID、24,135 个状态。光照、流体、红石时序及多步放置等仍有[覆盖边界](docs/survival.md)。

### 用 Rust 快速看结果

Rust 库 Nucleation 管理方块场景并提取模型，[无头光栅器](native/render.rs) 复用网格，输出正面、右侧、俯视和 30° 斜视四张 PNG。AI 也可以自由移动透视相机、穿墙、局部剖切，不需要游戏客户端或浏览器。

在 macOS arm64 上用 v2 场景运行 [五轮独立进程测试](tools/check.py)，每轮生成四张 960 × 960 图。渲染阶段中位数 **3.73 秒**，含建模、校验和导出的全流程中位数 **12.12 秒**，范围 10.01–22.34 秒。交互观察器另用 Metal 或 WebGL2 驻留网格，转动相机无需重新构建。

## 快速开始

以下命令适用于 `0.1.1` 和当前 `main`。本项目已在 macOS arm64、Python 3.12、JDK 21 和支持 Rust 2021 的工具链上运行。在仓库根目录执行以下命令。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m build_everything setup
python -m build_everything build examples/island.py --site air
```

首次准备需联网获取依赖和 Mojang 文件。也可把 `BE_PACK`、`BE_SERVER` 分别设为本地 1.20.1 原版客户端和服务端 JAR 的绝对路径，程序会复核校验和。仓库不附带原版 JAR、纹理或缓存网格。

`--site air` 声明场景外为空气。场地未知且缺少必要证据时，提交会被阻止。只运行可信 Python 脚本，实验前可查阅[隔离与回退](docs/experiments.md)。

打开 `out/angle.png` 看斜视图。其余输出包括三张正交图、材料清单 `materials.json`、构建报告 `result.json`、`scene.litematic` 和 `scene.schem`。两种投影均独立读回坐标与属性。

- Litematica 使用格式 6、正尺寸单区 `Main`。Sponge 使用 v3。两者的 DataVersion 均为 3465。
- 目前只处理方块状态，不含方块实体 NBT、实体和待执行刻。导入时核对原点、轴向和实际场地。需使用匹配 1.20.1 的 Litematica 和 MaLiLib，客户端加载尚未实测。

## 复现三版浮岛

执行 `tools/demo.sh`，在新目录依次生成空厅、钟机厅和薄壳版。脚本仅生成本地成品，Apple Silicon 上还会构建原生观察器。要回看这三版，可以启动网页观察器。

```sh
tools/demo.sh
python -m build_everything view --history .build/demo.runs --observatory-views --open
```

浏览器会自动打开，终端也会打印本机地址。看快速开始生成的单版时，把历史路径换成 `out.runs`。macOS 也可用 Swift 和 Metal 打包自己的观察器。

```sh
python tools/mac.py out/scene.litematic .build/Studio.app --history out.runs
open .build/Studio.app
```

| 操作 | 控制 |
| --- | --- |
| 自由观察 | WASD 移动，E / Q 升降，Shift 加速，方向键转头。网页点击后用鼠标，Esc 释放。Mac 支持拖动与滚轮变焦 |
| 场景机位 | 1–5 依次到全景、门口、主厅、齿轮和星图。Mac 上按 6 进入岩壳 |
| 同机位回看 | `[` 和 `]` 翻页并暂停跟随，L 回到最新，F 定位改动，H 开关差异轮廓 |

观察器只读、无碰撞，左上角显示相机坐标。每次成功构建追加一版，内容相同的重渲也计次。移动、截图和失败不计。观察器约每 0.5 秒检查索引，按需加载新网格并保留机位。每版的 `diff.json` 记录坐标、原状态和新状态。

<details>
<summary>自定义机位、历史目录与本机缓存</summary>

四张正交图的前三张分别从 +Z、+X、+Y 看向建筑。构建参数可用 `--views left back`、`--camera -28 16 1.02` 或 `--clip -8 53 0 25 80 14`。剖切只改变图片。透视相机以 Y 向上，偏航 0° 朝 −Z，90° 朝 +X，俯仰向上为正。可用 [Rust 相机](docs/observer.md) 截图，或用 `python -m build_everything watch out` 跟随静帧。

默认索引为 `out.runs/history.json`。请使用可信构建目录，文件哈希无法防止拥有写权限的程序同时篡改整个目录。Mac 应用绑定本机场景和缓存，移动工程后请用新的应用名重建。

</details>

## 测试与可选入服

```sh
python -m unittest discover -s tests -v
python tools/check.py
python -m build_everything check out/scene.litematic --site air
```

默认构建不连接服务器。上面的 v3 实测使用纯净 Fabric 测试服和原版结构模板。[可选测试服桥](docs/bridge.md) 是另一条仅限本机回环的路径，已做模拟测试。配置稳定校验环境和受控空地后才可显式排队。

```sh
python -m build_everything submit out/scene.litematic --port 9000 --offset 0 100 0
python -m build_everything status JOB
```

桥接服务复查完整数据、三格边界与实体，客户端在 40 刻后逐格回读。工具不会自动创建世界、接受 EULA 或回滚部分写入。

[分层与渐变](docs/island.md) · [网页性能与测量](docs/webgl.md)
