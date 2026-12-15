# WebGL2 自由观察

```sh
python -m build_everything.webgl out/scene.litematic --port 8757
```

打开终端输出的本机地址。WASD 移动，Q/E 升降，方向键转头，Shift 加速。点击画面可用鼠标转头，Esc 释放鼠标。相机可穿墙，观察期间不操作游戏或存档。视口左上角显示实时 XYZ、偏航、俯仰和视场角。可以用 `--position X Y Z --yaw DEG --pitch DEG --fov DEG` 设定起点，偏航 0° 朝 −Z，俯仰为正时向上。

给观测站示例加 `--observatory-views` 可用 1–5 跳到全景、门口、主厅、齿轮、星图。自定义场景可用 `#pose=x,y,z,yaw,pitch,fov` 将当前机位写入页面链接。

服务器启动时会核对场景收据并重跑 Java 1.20.1 生存校验。浏览器首加载下载一次同源纹理网格并上传 WebGL2 缓冲区，移动与转头在浏览器本地逐帧绘制。空闲时停止绘制。网格按批绘制，由 GPU 裁剪出视口的几何；没有面朝向剔除。材质采用原版纹理、方向光、顶点环境遮蔽和透明像素，半透明材质按批混合，重叠透明面存在深度排序近似。直接日照阴影保留在 Rust 静帧和逐帧观察器。浏览器需要 WebGL2；无法启动时会给出错误。

画面以浏览器设备像素为基础，最高 2 倍像素密度、约 207 万个渲染像素。性能复核可在 URL 加 `?metrics=1`，然后用开发者工具读取 `observerMetrics()` 查看浏览器报告的渲染器、画布分辨率和最近连续帧的时间戳。

Sodium 的渲染管理在相机或场景变化时更新区块可见列表。这里的网格在观察期间固定，单个场景的 GPU 批次已经达到目标，后续大场景可按测量结果再拆分。Lithium 优化游戏逻辑，这条纯观察路径直接省去游戏逻辑，保留生存校验作为加载门槛。[Sodium 的区块渲染管理](https://github.com/CaffeineMC/sodium/blob/dev/common/src/main/java/net/caffeinemc/mods/sodium/client/render/chunk/RenderSectionManager.java) · [Lithium 项目说明](https://github.com/CaffeineMC/lithium)

`tools/webgl-test.cjs` 可对启用观测站机位的示例做有头 Chrome 回归。脚本在独立临时浏览器配置中加载页面，模拟持续转头、贴墙、穿墙和室内转头。它核对键盘机位和实时 HUD，保存浏览器截图与 JSON，并确认运动期间没有持续请求渲染帧。机器需已安装 Chrome，并可从 Node 找到 `playwright-core`。

```sh
node tools/webgl-test.cjs http://127.0.0.1:8757/ /path/to/webgl-evidence
```
