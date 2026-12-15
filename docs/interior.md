# 进入迎风观测站钟楼

默认示例在旧钟楼外壳里加了一间可进入的钟机厅。由南门进入，黄铜与灰蓝地面嵌花引向钟机。巨大的铜齿轮悬在两座深色石基上，铜绿辐条连接金色轴心，轴下用链条挂着摆锤。西侧安排读图长椅、书架和青釉星图台，东侧两格宽的楼梯上到检修楼廊。靠楼廊的旧塔墙开口完全在外壳内。原来回缩的窗、梁下吊灯和上下两层观察位置形成进深。钟机是静态方块构造。

`examples/clock_interior.py` 分出钟机、楼廊和陈设三个可单独调用的函数。它们属于这个示例。相同种子下运行 `--params '{"interior":false}'` 可回到改造前的 75,195 方块场景，其坐标与原状态指纹相同。`detail=false` 同时关掉展示用的钟面凸廊和内饰。

## 在 Java 1.20.1 的已核验快照里选机位

```sh
python -m build_everything build examples/island.py --site air -o .build/clock-interior
python -m build_everything build examples/island.py --site air --params '{"interior":false}' -o .build/clock-before

python -m build_everything.observer .build/clock-before/scene.litematic \
  --position 7.5 59.4 10.5 --yaw 0 --pitch 13 --fov 78 --size 800 --output .build/clock-before.png

python -m build_everything.observer .build/clock-interior/scene.litematic \
  --position 7.5 59.4 10.5 --yaw 0 --pitch 13 --fov 78 --size 800 --output .build/clock-after.png

python -m tools.interior .build/clock-interior/scene.litematic \
  --room 10 64 0 15 66 3 --distance 6 --fov 70 \
  --subject 7 64 3 --subject 10 65 1 --subject 7 59 3 --output .build/clock-mechanism.png

python -m tools.interior .build/clock-interior/scene.litematic \
  --room -2 60 3 5 63 7 --distance 5 --fov 69 \
  --subject 0 58 1 --subject 1 58 1 --subject -1 59 1 --output .build/clock-chart.png
```

`--room` 指定从建筑图或位置查询取得的搜索范围，六个整数依次为最小和最大 XYZ。每个 `--subject` 是希望在画面里看见的实际方块位置。脚本枚举室内空气格，用三维格线遍历验证射线先命中目标，再按可见目标数量、取景距离和余量评分。它保守地把玻璃、链条等部分透明方块也视作遮挡。最后把选中的位姿交给 Rust，输出 PNG 和可复查的目标、机位格与场景指纹。选择机位时会检查墙体遮挡，自由观察相机仍可无碰撞穿墙。

| 观察点 | XYZ | 水平角 / 俯仰 / 视场 |
| --- | --- | --- |
| 主厅前后对比 | 7.5, 59.4, 10.5 | 0° / 13° / 78° |
| 齿轮近景 | 14.5, 65.62, 3.5 | 276.340° / −22.116° / 70° |
| 星图近景 | −0.5, 62.62, 4.5 | 18.435° / −50.134° / 69° |

从南向北看时水平角为 0°，正俯仰朝上。随建造生成的 `angle.png` 是独立外景。改造后的图片与投影共用同一份已核验场景。钟机、星图及楼梯可通过输出的 `.litematic` 或 `.schem` 查看。
