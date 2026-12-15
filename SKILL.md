---
name: build-everything
description: 用 Python 创作 Minecraft Java 1.20.1 建筑，检查方块、渲染或导出投影。
---

任意可信 Python 脚本可定义 `build(**params)` 并返回 `build_everything.Scene`。可以自写模块、类或 Rust 工具。
`python -m build_everything build 设计.py --site air` 返回 JSON，air 表示场景外为空气。查询入口有 `info`、`info --block oak_log` 和 `build --help`。
用户要进入场景时用 `python -m build_everything view --history out.runs --open`，由 GPU 实时绘制 Rust 生成的网格。`info view` 查询单版、Mac 原生与无头截图入口。
按需查阅 [工具清单](.agents/skills/build-everything/SKILL.md)、[环境与命令](README.md)、[示例](examples/) 和 [独立实验](docs/experiments.md)。提交世界是独立操作。
