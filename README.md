# Build Everything

面向能读写 Python 的 AI。当前唯一目标为 Minecraft Java **1.20.1**。参考图或描述由创作者或多模态模型理解，项目执行任意可信设计脚本。默认无头，Rust 的 Nucleation 保存方块、提取模型并导出，Rust 光栅器输出 PNG。没有内置图生楼模型、Axiom 或游戏客户端依赖。

## 运行

本机使用 Python 3.12、JDK 21、Rust 2021 和 macOS arm64。首次准备需联网取得依赖及 Mojang 文件。也可将 `BE_PACK` 和 `BE_SERVER` 指向本地 1.20.1 原版客户端和服务端 JAR 的绝对路径，程序会复核校验和。仓库和 Git bundle 不含原版 JAR、纹理或缓存网格。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m build_everything setup
python -m build_everything build examples/island.py --site air
```

`--site air` 声明外部是空气。未知场地的缺失证据会阻断提交。任意脚本提供 `build(**params)` 返回 Scene。单点、整批写入都检查坐标、ID 和属性。一个 Scene 是原子编辑区，支持同批完成多格结构。提交时重查完整场景，包括被移除支撑影响的邻居。失败不出新图、网格或投影，之前的已通过版本可回看，旧件提交会被阻断。

```python
from build_everything import Scene

def build(length=12):
    s = Scene()
    s.box((0, 0, 0), (length, 0, 4), "stone")
    s.put((1, 1, 1), "oak_log[axis=x]")
    return s
```

`python -m build_everything info` 查询已有工具，`info brush`、`info --block oak_stairs` 查询参数。可自由另写函数、类和模块。Python 直接调用用 `s.commit(site="air")` 取得 Verified，`verified.edit()` 返回独立编辑区。公共渲染、导出只接受已通过的内容。[原版证据、覆盖和诊断](docs/survival.md) 给出未证明的动态行为。失败时检查 stderr JSON 里的 report_path。

## 成品与观察

同一份场景产生 `out/scene.litematic`、`out/scene.schem`、`materials.json`、`result.json` 和四张 PNG。投影是正尺寸单 Main 区域、格式 6，Sponge 为 v3，DataVersion 均为 3465。两种格式都独立读回坐标和属性。未涵盖方块实体 NBT、实体与待执行刻。使用匹配 Java 1.20.1 的 Litematica 和 MaLiLib，导入时注意投影原点和正负方向，空地假设不能替代实际场地检查。未在客户端安装验证。

四幅正交图依次从 +Z、+X、+Y 看向建筑，第四幅从水平角 45°、俯角 30° 观察。可使用 `--views left back`、`--camera -28 16 1.02` 或 `--clip -8 53 0 25 80 14`。剖切只改变 PNG。Y 朝上，透视相机 yaw 0 朝 −Z，90 朝 +X，pitch 向上为正。截图用 [Rust 透视相机](docs/observer.md)，静帧跟随用 `python -m build_everything watch out`。

```sh
python -m build_everything.webgl --history out.runs --observatory-views --port 8757
# 在另一个终端中使用同一环境。Mac 需要 Swift 和 Metal。
python tools/mac.py out/scene.litematic .build/Studio.app --history out.runs
open .build/Studio.app
```

打开 [网页](http://127.0.0.1:8757/)，或双击本机生成的应用。观察器只读、无碰撞。WASD 移动，E/Q 升降，Shift 加速，方向键转头。Mac 可拖动、滚轮变焦，网页点击后可用鼠标，Esc 释放。1–5 分别到全景、门口、主厅、齿轮和星图。HUD 显示相机位置。按 `[` 或 `]` 回看并暂停跟随，L 回最新，F 定位改动附近。

同一个输出名每次成功构建都在 `out.runs/history.json` 末尾增加版本，重渲相同内容也计次。相机移动、截帧和失败都不计。完整 `diff.json` 每行记录 [x,y,z,原状态,新状态]。索引约每 0.5 秒检查一次，网格按需加载，切换保留相机。使用受信的稳定构建目录。文件哈希用于检测变化，不能防止有本地写权限的代码同时伪造整个目录。Mac 应用绑定构建时的本地场景和缓存，移动工程后用上面命令重建。若目录名已存在，另选一个新 .app 名字。

[网页性能与测量](docs/webgl.md) · [层次与渐变](docs/island.md) · [室内自动取景](docs/interior.md) · [选区节材](docs/hollow.md) · [隔离与回退](docs/experiments.md) · [可选美学引导](skills/architecture-advice/SKILL.md)

## 核验与可选入服

```sh
python -m unittest discover -s tests -v
python tools/check.py
python -m build_everything check out/scene.litematic --site air
```

[测试服桥](docs/bridge.md) 仅用于独立回环测试服。配置稳定校验环境和受控临时空地后，通过 `python -m build_everything submit out/scene.litematic --port 9000 --offset 0 100 0` 显式排队，`python -m build_everything status JOB` 查结果。服务端复查完整数据、三格边界和实体，客户端在 40 刻后逐格回读。没有自动连接、创建世界、接受 EULA 或回滚部分写入。模拟测试不构成真服验收。

## 重建三版浮岛

运行 setup 后执行 `tools/demo.sh`，会在全新目录中生成空厅、带内饰和节材版。脚本只生成本地成品。Apple Silicon 上会额外构建一个绑定本机缓存的原生观察器。想单独重现同剖面对照，参阅[浮岛薄壳](docs/hollow.md)。

差异默认隐藏。按 H 查看当前版本相对上一版新增的绿色 +、原位置已删除的红色 −、替换的黄色 ~。再次按 H 关闭。F 只移动相机。原生版 6 键可以直达薄壳内部。Mac 先前已运行的旧二进制需要重新打开新程序才能取得新快捷键。网页的旧脚本只需刷新一次。正式索引记录的是在受信工程内构建成功的各版，离线回放无需游戏或服务器。
