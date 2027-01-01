"""Open Motion Forge GLBs in fresh scenes and export the reimported sampled positions."""

import argparse
import json
import sys
from pathlib import Path

import bpy


def audit(asset, output):
    if output.exists():
        raise FileExistsError(output)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 60
    result = bpy.ops.import_scene.gltf(filepath=str(asset.resolve()))
    if "FINISHED" not in result:
        raise RuntimeError("glTF import failed")
    (armature,) = [obj for obj in scene.objects if obj.type == "ARMATURE"]
    (action,) = bpy.data.actions
    if action.frame_range[0] != 0:
        raise ValueError("glTF animation must start at frame zero")
    ends = [obj for obj in scene.objects if obj.type == "EMPTY" and obj.parent_type == "BONE"]
    labels = [bone.name for bone in armature.pose.bones] + [obj.name for obj in ends]
    frames = []
    for i in range(round(action.frame_range[1]) + 1):
        scene.frame_set(i)
        frames.append(
            [list(armature.matrix_world @ bone.head) for bone in armature.pose.bones]
            + [list(obj.matrix_world.translation) for obj in ends]
        )
    output.write_text(json.dumps(dict(names=labels, xyz=frames), allow_nan=False), "utf-8")


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("requires a fresh Blender background process")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    args.output.mkdir(parents=True, exist_ok=False)
    for path in args.inputs:
        audit(path, args.output / (path.stem + ".json"))
