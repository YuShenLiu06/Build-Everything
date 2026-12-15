"""Conservative reachability under declared conditions. Unknown evidence blocks release."""

from collections import Counter
from itertools import product
import numpy as np
from .registry import VERSION, state
from .vanilla import CATALOG, checks, lookup

AIR = "minecraft:air"
DIRS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
FACING = {
    "east": DIRS[0],
    "west": DIRS[1],
    "up": DIRS[2],
    "down": DIRS[3],
    "south": DIRS[4],
    "north": DIRS[5],
}
UNAVAILABLE = set(
    """petrified_oak_slab barrier bedrock reinforced_deepslate budding_amethyst spawner end_portal_frame end_portal
command_block repeating_command_block chain_command_block light structure_block structure_void
jigsaw end_gateway cave_air void_air""".split()
)
SIMPLE = set(
    """Block RotatedPillarBlock GlassBlock StainedGlassBlock StairBlock SlabBlock
GrassBlock GravelBlock SandBlock LanternBlock FlowerBlock TallGrassBlock LeavesBlock
ChainBlock TorchBlock WallTorchBlock PoweredBlock SnowyDirtBlock RootedDirtBlock
MossBlock MudBlock AmethystBlock TintedGlassBlock LightningRodBlock TallFlowerBlock
WoolCarpetBlock DropExperienceBlock GlazedTerracottaBlock IronBarsBlock StainedGlassPaneBlock
FenceBlock WallBlock WeatheringCopperFullBlock DoorBlock BedBlock""".split()
)

RULE = {
    "unavailable": (
        "违规",
        "常规生存无法取得或直接布置此方块",
        "换用可取得的原料或普通装饰方块",
    ),
    "dry_double": (
        "违规",
        "上下半砖合并后会排出水，双层台阶不保留含水状态",
        "把 double 的 waterlogged 改成 false",
    ),
    "support": (
        "违规",
        "原版 canSurvive 拒绝了当前附着面或植物基底",
        "在对应位置增加稳固支撑。普通草花可用泥土标签内方块或耕地",
    ),
    "gravity": (
        "违规",
        "原版 FallingBlock.isFree 判定下方可穿过，重力刻将触发下落",
        "在下方放置稳定实心块或改用不受重力影响的材料",
    ),
    "pair": (
        "违规",
        "门、床或双格植物的另一半缺失或状态不一致",
        "同步生成相邻的两半，保持方向和共享属性一致",
    ),
    "cover": (
        "违规",
        "原版 canBeGrass 不满足，遮挡使草方块在随机刻退化",
        "移开上方遮挡，或把被覆盖的基底换为砂土",
    ),
    "shape": (
        "违规",
        "原版 updateShape 在邻居更新后返回了不同状态",
        "按 expected 修改朝向、连接或相邻构件后重跑",
    ),
    "leaves": (
        "违规",
        "原版 updateDistance 返回不同叶距。永久树叶同样会更新距离",
        "按最近原木沿六邻接叶片的最短距离重算，上限 7",
    ),
    "snow_light": (
        "待查",
        "薄雪层的承托和邻居更新已通过，但原版会在方块光照大于 11 时于随机刻融化",
        "当前校验器缺少方块光照证据入口；需要严格交付时可改用完整雪块表现积雪",
    ),
    "decay": (
        "待查",
        "非永久树叶的生成途径和腐烂未获证实",
        "用剪刀采集并手放 persistent=true，重算 distance",
    ),
    "weather": ("待查", "未打蜡的铜制品可能氧化", "在设计代码中选同阶段的 waxed_ 版本"),
    "power": (
        "违规",
        "该组合含直接供电的敏感方块，放置触发后不能保持目标状态",
        "移开相邻电源或改用无触发行为的方块",
    ),
    "redstone": (
        "待查",
        "电路、触发时序或瞬态状态未由完整世界验证",
        "隔离动力源，改用静态构件或提供完整电路模拟证据",
    ),
    "liquid": (
        "待查",
        "流体扩散、含水状态和后续流体刻尚未模拟",
        "改为干态或单独验证液体边界与后续刻",
    ),
    "spread": (
        "待查",
        "附近有可传播的草方块，泥土在光照合适时可能改变",
        "改为砂土，或排除可传播的相邻草方块",
    ),
    "context": (
        "待查",
        "缺少边界外方块，无法确认支撑或更新",
        "补齐场地。独立空地设计可明确 --site air",
    ),
    "scheduled": (
        "待查",
        "原版安排了未模拟的后续刻",
        "移除动态组件或补充对应刻的稳定性证据",
    ),
    "unmodeled": (
        "待查",
        "未确认获取方式、摆放途径或全部依赖行为",
        "用 info --block 查询状态，换成已验证构件或补充规则证据",
    ),
    "engine": ("待查", "原版校验器未完整运行", "用 JDK 21 和 setup 准备版本资源后重跑"),
    "range": ("违规", "整个结构的高度超过主世界可建高度", "缩小垂直范围到 384 格以内"),
}


def split(block):
    key, _, tail = block.partition("[")
    return key[10:], dict(p.split("=") for p in tail[:-1].split(",")) if tail else {}


def category(raw):
    name, props = split(raw)
    cls, item, ticking = CATALOG["minecraft:" + name][1:]
    if name == "air":
        return "air"
    if name in UNAVAILABLE or name.startswith("infested_"):
        return "unavailable"
    if (
        cls == "SlabBlock"
        and props.get("type") == "double"
        and props.get("waterlogged") == "true"
    ):
        return "dry_double"
    if cls == "SnowLayerBlock":
        return "snow_light"
    if name in ("water", "lava", "bubble_column") or props.get("waterlogged") == "true":
        return "liquid"
    if (
        name == "tnt"
        or "redstone_" in name
        and name != "redstone_block"
        or props.get("powered") == "true"
    ):
        return "redstone"
    if cls.startswith("Weathering") and ticking:
        return "weather"
    if cls == "LeavesBlock" and props.get("persistent") != "true":
        return "decay"
    if cls == "BedBlock" and props.get("occupied") == "true":
        return "unmodeled"
    if cls == "DoorBlock" and props.get("open") == "true":
        return "redstone"
    if cls == "LightningRodBlock" and props.get("powered") != "false":
        return "redstone"
    if (
        cls not in SIMPLE
        or item == "air"
        or (ticking and cls not in {"LeavesBlock", "GrassBlock"})
    ):
        return "unmodeled"
    return "candidate"


def coverage():
    return {
        "version": VERSION,
        "ids": len(CATALOG),
        "states": dict(Counter(category(n) for n in lookup())),
    }


def add(p, d):
    return tuple(a + b for a, b in zip(p, d))


class SurvivalError(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__(f"{VERSION}: {len(report['issues'])} survival findings")


def inspect_scene(snapshot, site="unknown"):
    if site not in ("unknown", "air"):
        raise ValueError("site must be unknown or air")
    grid, palette, origin = snapshot
    names = [state(s, f"palette[{i}]") for i, s in enumerate(palette)]
    if names != palette or names[0] != AIR:
        raise ValueError("Expected a complete canonical palette with air at zero")
    cells = {
        tuple((pos + origin).tolist()): names[grid[tuple(pos)]]
        for pos in np.argwhere(grid != 0)
    }
    issues = []
    categories = {s: category(s) for s in names}

    def cell(p):
        if site == "unknown" and not all(
            o <= v < o + n for o, v, n in zip(origin, p, grid.shape)
        ):
            return None
        return cells.get(p, AIR)

    def problem(p, code, q=None, expected=None, detail=None):
        kind, why, fix = RULE[code]
        if code == "support":
            expected = "合法植物基底或匹配的承托面"
            if (cell(p) or "").startswith("minecraft:snow["):
                expected = "满足原版雪层承托标签或形状规则的下方方块"
                why = "原版 canSurvive 拒绝该承托；邻居更新会使雪层变为空气"
                fix = "更换下方承托（如完整石块或完整雪块），然后复查方块光照"
        if code == "snow_light":
            q = None
            expected = "雪层位置的方块光照不高于 11"
        if code == "gravity":
            expected = "下方有重力方块不能穿过的支撑"
        issues.append(
            dict(
                position=p,
                block=cell(p),
                rule=code,
                verdict=kind,
                neighbor=dict(position=q, block=cell(q)) if q is not None else None,
                expected=expected or "可取得、可放置且更新后保持原状态",
                why=why,
                fix=fix,
                detail=detail,
            )
        )

    if grid.shape[1] > 384:
        problem(origin, "range")
    for p, raw in cells.items():
        code = categories[raw]
        if code not in ("air", "candidate", "snow_light"):
            problem(p, code)
        name, props = split(raw)
        cls = CATALOG["minecraft:" + name][1]
        if cls in ("DoorBlock", "TallFlowerBlock", "DoublePlantBlock", "BedBlock"):
            part = "part" if cls == "BedBlock" else "half"
            opposite = {
                "upper": "lower",
                "lower": "upper",
                "head": "foot",
                "foot": "head",
            }
            delta = FACING[props["facing"]] if part == "part" else (0, 1, 0)
            if props[part] in ("head", "upper"):
                delta = tuple(-a for a in delta)
            q = add(p, delta)
            wanted = raw.replace(
                part + "=" + props[part], part + "=" + opposite[props[part]]
            )
            if cell(q) != wanted:
                problem(p, "context" if cell(q) is None else "pair", q, wanted)
        if name == "tnt" or cls == "DoorBlock":
            for direction in DIRS:
                q = add(p, direction)
                if cell(q) == "minecraft:redstone_block":
                    problem(p, "power", q, "无直接供电")
        if name == "dirt":
            for direction in product((-1, 0, 1), range(-1, 4), (-1, 0, 1)):
                q = add(p, direction)
                if (cell(q) or "").startswith("minecraft:grass_block"):
                    problem(p, "spread", q, "稳定的土层")
                    break
        if site == "unknown":
            for d in DIRS:
                q = add(p, d)
                if cell(q) is None:
                    problem(p, "context", q, "已知邻域")
                    break
    ran = False
    try:
        for p, code, q, target in checks(snapshot, site):
            detail = (
                {"state_after_neighbor_update": target}
                if code == "support" and target
                else None
            )
            problem(p, code, q, target, detail)
        ran = True
    except Exception as e:
        problem(next(iter(cells), origin), "engine", detail=str(e))
    counts = Counter(i["rule"] for i in issues)
    invalid = {i["position"] for i in issues if i["verdict"] == "违规"}
    pending = {i["position"] for i in issues} - invalid
    return {
        "version": VERSION,
        "site": site,
        "vanilla_checked": ran,
        "blocks": len(cells),
        "verdict": "违规" if invalid else "待查" if pending else "可达",
        "counts": {
            "invalid": len(invalid),
            "unknown": len(pending) if ran else len(cells) - len(invalid),
            "reachable": len(cells) - len(invalid) - len(pending) if ran else 0,
        },
        "rules": dict(counts),
        "issues": issues,
        "retry": "python -m build_everything check FILE --site " + site,
    }


def require(snapshot, site="unknown"):
    report = inspect_scene(snapshot, site)
    if report["verdict"] != "可达":
        raise SurvivalError(report)
    return report
