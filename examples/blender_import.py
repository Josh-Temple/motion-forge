"""In a fresh background Blender, import one Motion Forge BVH and optionally export a GLB."""

import argparse
import json
import sys
from pathlib import Path

import bpy


def import_motion(path):
    scene = bpy.context.scene
    result = bpy.ops.import_anim.bvh(
        filepath=str(path.resolve()),
        target="ARMATURE",
        global_scale=1.0,
        frame_start=1,
        use_fps_scale=False,
        update_scene_fps=True,
        update_scene_duration=True,
        use_cyclic=False,
        rotate_mode="QUATERNION",
        axis_forward="-Z",
        axis_up="Y",
    )
    obj = bpy.context.object
    if "FINISHED" not in result or obj.type != "ARMATURE":
        raise RuntimeError("BVH import did not produce an armature")
    obj.data.display_type = "STICK"
    obj.show_in_front = True
    action = obj.animation_data.action
    scene.frame_start = int(action.frame_range[0])
    scene.frame_end = int(action.frame_range[1])
    scene.frame_set(scene.frame_start)
    return obj


def audit(obj, path):
    scene = bpy.context.scene
    # Compare the animated joint heads, not display tails chosen by Blender.
    names = [b.name for b in obj.pose.bones]
    frames = []
    for i in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(i)
        frames.append([list(obj.matrix_world @ obj.pose.bones[k].head) for k in names])
    scene.frame_set(scene.frame_start)
    path.write_text(
        json.dumps(dict(names=names, xyz=frames, fps=scene.render.fps / scene.render.fps_base)),
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bvh", type=Path)
    parser.add_argument("--blend", type=Path)
    parser.add_argument("--glb", type=Path)
    parser.add_argument("--audit", type=Path, help="local diagnostic only")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if not bpy.app.background or bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("run in a clean Blender background process with --factory-startup")
    for path in (args.blend, args.glb, args.audit):
        if path is not None:
            if path.exists():
                raise FileExistsError(path)
            path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = import_motion(args.bvh)
    if args.audit:
        audit(obj, args.audit)
    if args.glb:
        result = bpy.ops.export_scene.gltf(
            filepath=str(args.glb.resolve()),
            export_format="GLB",
            use_selection=True,
            export_animations=True,
            export_frame_range=True,
            export_force_sampling=True,
            export_anim_slide_to_zero=True,
            export_yup=True,
        )
        if "FINISHED" not in result:
            raise RuntimeError("glTF export failed")
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))


if __name__ == "__main__":
    main()
