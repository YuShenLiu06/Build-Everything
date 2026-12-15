# Rust 无头透视截图

给用户打开可进入的实时三维场景时，请运行 `python -m build_everything view --history out.runs --open`。只有单版时可用 `python -m build_everything view out/scene.litematic --open`。参见 [GPU 实时观察器](webgl.md)。

观察器读取已通过 Build Everything 生存校验的 Java 1.20.1 `.litematic`。它使用同一套方块模型、纹理、环境遮蔽、日照阴影和 2× 线性超采样渲染，进入透视模式时会裁剪眼前 0.05 格以内的几何。位置是原始场景的绝对 XYZ 坐标，Y 向上，偏航 0° 朝 −Z，偏航 90° 朝 +X，俯仰为正时向上看。FOV 默认 70°，图像为正方形。默认四张构建预览沿用原机位和投影。

## 无头截帧

```sh
python -m build_everything.observer out/scene.litematic \
  --position 11.5 61.65 7 --yaw 335 --pitch -12 --fov 70 --output inside.png
```

终端 JSON 给出相机位姿、方块场景的哈希、包围盒、三角面数、尺寸及耗时。位置在方块内部时仍可截帧。也可以逐次改变 XYZ，沿同一方向查看墙体两侧。

## 复用同一场景拍多张图

```python
from pathlib import Path
from build_everything.observer import Observer, Pose, write_png

camera = Observer(Path("out/scene.litematic"), 800)
with camera.session() as stream:
    for i, z in enumerate([22, 7]):
        write_png(Path(f"shot-{i}.png"), stream.frame(Pose((11.5, 61.65, z))))
```

相机加载时复核场景收据与生存规则。一次会话只读一份快照，Rust 子进程复用网格与阴影图。
