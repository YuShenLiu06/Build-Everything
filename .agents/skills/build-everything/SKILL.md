---
name: build-everything
description: 在 Minecraft Java 1.20.1 建模、校验、导出投影、拍摄 Rust 静帧，或给用户打开可自由飞行的实时 GPU 观察器。用户说“打开 Rust 渲染让我进去看”时使用 view。
---

# Build Everything 工具清单

在仓库根目录使用已配置的 Python 环境。[安装与示例](../../../README.md) · [模型与脚本](../../../examples/) · [隔离实验](../../../docs/experiments.md)

## 给用户打开实时三维画面

- **`view`** 使用 Rust 生成的场景网格，WebGL2 在 GPU 上绘制。运行 `python -m build_everything view --history out.runs --open`，按实际输出目录替换 `out.runs`。用户可穿墙飞行、原位回看历史，按 H 查看差异。保留本机进程并返回实际网址。
- 仅有带 `result.json` 的单版投影时用 `python -m build_everything view out/scene.litematic --open`。可加 `--position X Y Z --yaw 0 --pitch 0 --fov 70`。端口冲突可用 `--port 0`。详见[观察器](../../../docs/webgl.md)。
- 用户需要 Mac 原生窗口时，用 `python tools/mac.py out/scene.litematic .build/Studio.app --history out.runs && open .build/Studio.app`。Apple Silicon 上使用 Metal，已有同名应用时换用新文件名。

## 给 AI 截图和检查

- `python -m build_everything.observer out/scene.litematic --output still.png` 用 Rust 无头相机拍一张透视图。可多次改位姿或用 Python 的 `Observer.session()` 批量取帧。[相机参数](../../../docs/observer.md) · [室内选点](../../../docs/interior.md)
- `python -m build_everything watch out` 仅跟随构建生成的静态 PNG。

## 创作与校验

可信 Python 文件定义 `build(**params)` 返回 `Scene`。可以自由写函数、类、模块和 Rust 工具，以下能力按需使用。

| 用途 | 工具 |
| --- | --- |
| 放置、读取、批处理 | `put` 单格，`get` 读取，`box` 长方体，`paint` 批量配色，`brush` 掩码笔刷 |
| 坐标与取样 | `grid` 坐标网格，`random_field` 可复现随机，`noise` 分轴连续噪声，`gradient` 分段映射，`surface` 表层 |
| 编辑与交付 | `state` 规范化方块状态，`snapshot` 查看数据，`commit` 校验，`Verified.edit()` 新建编辑区，`Verified.export()` 导出 |
| 构建与核查 | `setup` 环境，`build` 建模和出图，`check` / `audit` 复核，`coverage` 规则覆盖，[选区挖空](../../../docs/hollow.md) |
| 可选世界操作 | [受控测试服](../../../docs/bridge.md)的 `read`、`submit`、`status` 与观察独立，仅按明确授权使用 |

`python -m build_everything info` 列出工具。追加 `view`、`brush` 或 `--block oak_log` 查参数。独立空地示例为 `python -m build_everything build examples/island.py --site air`。场景外为空气时才用 `--site air`。校验失败按报告修正，避免误用上次成功版本。
