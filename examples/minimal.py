from build_everything import Scene


def build():
    scene = Scene()
    scene.box((-2, 0, -1), (2, 0, 1), "stone")
    scene.put((0, 1, 0), "oak_log[axis=x]")
    scene.put((1, 1, 0), "oak_stairs[facing=west]")
    return scene
