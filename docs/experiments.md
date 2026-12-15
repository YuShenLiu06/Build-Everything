# 做实验与退回稳定版

在干净仓库里选择新名字。普通实验用 `tools/experiment.sh worktree attic01`。它会在 `~/.codex/worktrees/attic01/Build-Everything` 建分支和目录。使用 Codex Desktop 时，把该检出关联到当前聊天。工作树共享 Git 对象库、引用和仓库配置。它隔离工作文件，没有权限隔离能力。

改 Rust 渲染器、校验器或编译链可用 `tools/experiment.sh core mesh01`。它用独立 Git 数据克隆到本仓 `.build/experiments/mesh01`，移除远端。两种方式都默认从 `stable-0.1.0` 开始，末尾可指定其他已复核的提交。各自使用自己的虚拟环境、`.build` 和输出目录。原版 JAR 可以用只读绝对路径共享。不要提供服务器令牌或把实验输出写入正式版本目录。运行任意 Python 代码需要信任代码本身。

在实验目录内可直接写类、改 Python 和 Rust。将实验更改保存为本地提交，然后在该目录运行 `tools/experiment.sh rollback`。有未保存的修改时会拒绝。它把当前检出切回记录的起始提交，原实验分支可继续查看。已有输出文件与历史保留，恢复后构建可另取新的输出名。

稳定版只选择人工复核过的改动。在干净稳定检出中重新测试、构建、审计投影，再显式提交到本地测试服。独立核验可以执行 `python -m build_everything audit /path/to/scene.litematic --site air`。不要从实验目录导入 Python 模块或接受单独的成功标记。没有自动合并、推送、重置历史或发布步骤。
