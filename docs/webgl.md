# WebGL2 自由观察

```sh
python -m build_everything view out/scene.litematic --open
```

`--open` 在服务绑定本机地址后打开默认浏览器。省略它可按终端返回的网址手动打开。用 `--port 0` 自动选择空闲端口。`python -m build_everything.webgl` 仍可使用同一 GPU 入口。滚轮变焦。WASD 移动，Q/E 升降，方向键转头，Shift 加速。点击画面可用鼠标转头，Esc 释放鼠标。相机可穿墙，观察期间不操作游戏或存档。视口左上角显示实时 XYZ、偏航、俯仰和视场角。可以用 `--position X Y Z --yaw DEG --pitch DEG --fov DEG` 设定起点，偏航 0° 朝 −Z，俯仰为正时向上。

给观测站示例加 `--observatory-views` 可用 1–5 跳到全景、门口、主厅、齿轮、星图。自定义场景可用 `#pose=x,y,z,yaw,pitch,fov` 将当前机位写入页面链接。

加载单个投影时会核对场景收据并重跑 Java 1.20.1 生存校验。跟随历史时复用成功构建的 Rust 网格并核对指纹。浏览器首加载下载一次同源纹理网格并上传 WebGL2 缓冲区，移动与转头在浏览器本地逐帧绘制。空闲时停止绘制。网格按批绘制，由 GPU 裁剪出视口的几何；没有面朝向剔除。材质采用原版纹理、方向光、顶点环境遮蔽和透明像素，半透明材质按批混合，重叠透明面存在深度排序近似。直接日照阴影见 [Rust 静态截图](observer.md) 和 Mac 原生 Metal 观察器。浏览器需要 WebGL2，无法启动时会给出错误。

画面以浏览器设备像素为基础，最高 2 倍像素密度、约 207 万个渲染像素。性能复核可在 URL 加 `?metrics=1`，然后用开发者工具读取 `observerMetrics()` 查看浏览器报告的渲染器、画布分辨率和最近连续帧的时间戳。

Sodium 的渲染管理在相机或场景变化时更新区块可见列表。这里的网格在观察期间固定，单个场景的 GPU 批次已经达到目标，后续大场景可按测量结果再拆分。Lithium 优化游戏逻辑，这条纯观察路径直接省去游戏逻辑，保留生存校验作为加载门槛。[Sodium 的区块渲染管理](https://github.com/CaffeineMC/sodium/blob/dev/common/src/main/java/net/caffeinemc/mods/sodium/client/render/chunk/RenderSectionManager.java) · [Lithium 项目说明](https://github.com/CaffeineMC/lithium)

`tools/webgl-test.cjs` 可对启用观测站机位的示例做有头 Chrome 回归。脚本在独立临时浏览器配置中加载页面，模拟持续转头、贴墙、穿墙和室内转头。它核对键盘机位和实时 HUD，保存浏览器截图与 JSON，并确认运动期间没有持续请求渲染帧。机器需已安装 Chrome，并可从 Node 找到 `playwright-core`。

```sh
node tools/webgl-test.cjs http://127.0.0.1:8757/ /path/to/webgl-evidence
```

## 跟随已验收的修订

```sh
python -m build_everything view --history out.runs --open --observatory-views
```

同一个标签页每 0.5 秒检查版本索引，默认跟随最新版本。切换场景时保留观察位置和朝向。按 `[`、`]` 回看并暂停跟随，按 L 回到最新，当前版本有改动中心时可按 F 查看。视口内显示当前和最新版本、方块总数和本次的增删改数量。服务端只读取索引列出的网格，并验证其 SHA-256。新版网格通过校验并载入 GPU 后才替换当前画面。

树叶与草使用带单图块 mip 层级的纹理数组。各材质边缘独立采样，防止贴图串色，配合多重采样的透明覆盖降低移动时的亮暗跳动。彩色玻璃保留独立透明混合。

比较草叶采样时，可在开发者测量链接同时打开 `?metrics=1&filter=nearest`，对照默认的逐图块 mip 和透明覆盖。该参数用于诊断，正常入口自动打开过滤。

按 H 开关差异轮廓，默认关闭。开启才读取当前版本的 `diff.json`。绿色 + 标新增，红色 − 标原删除位置，黄色 ~ 标同位置的方块或属性更改。图例同时给出比较的两版和三类数量。轮廓可透视建筑；大批相邻差异合并为外壳棱线，避免在大开挖区域重复描绘内部网格。关闭 H 后恢复纯场景观察。
