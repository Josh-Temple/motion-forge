"""Native action library for the 11 compatible Motion Forge BVHs. Run via research.library."""

import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_import import audit, import_motion  # noqa: E402


def signature(obj):
    return [
        (
            b.name,
            b.parent.name if b.parent else None,
            tuple(v for row in b.matrix_local for v in row),
        )
        for b in obj.data.bones
    ]


def create(paths, output):
    if output.exists() or output.suffix.lower() != ".blend":
        raise ValueError("specify a new .blend file")
    if bpy.data.filepath or "--factory-startup" not in sys.argv:
        raise RuntimeError("use a clean background process")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Motion Forge"
    rig = None
    notes = bpy.data.texts.new("Motion Forge - Actions")
    notes.write("Motion Forge / Phase 01\n60 fps / metres / Blender Z up\n\n")
    notes.write("Select the rig and choose an action in the Action Editor.\n")
    notes.write("Set the scene end to the last frame below for looping.\n\n")
    for i, path in enumerate(paths, 1):
        obj = import_motion(path)
        if scene.render.fps != 60 or abs(scene.render.fps_base - 1) > 1e-6:
            raise ValueError(f"mixed timebases at {path.name}")
        action = obj.animation_data.action
        action.name = f"{i:02} {path.stem}"
        action.use_fake_user = True
        action.use_frame_range = True
        action.frame_start = scene.frame_start
        action.frame_end = scene.frame_end
        notes.write(f"{action.name:24s}  1 to {scene.frame_end}\n")
        if rig is None:
            rig = obj
        else:
            if signature(obj) != signature(rig):
                raise ValueError(f"rest rig differs in {path.name}")
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.armatures.remove(data)
        rig.animation_data.action = action
    rig.name = "Motion Forge"
    rig.data.name = "Mannequin"
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    scene.frame_set(1)
    scene.unit_settings.system = "METRIC"
    for area in bpy.context.screen.areas:
        space = area.spaces.active
        if area.type == "DOPESHEET_EDITOR":
            space.mode = "ACTION"
        elif area.type == "VIEW_3D":
            space.overlay.show_floor = False
            space.overlay.show_axis_x = False
            space.overlay.show_axis_y = False
            space.overlay.show_cursor = False
            space.region_3d.view_perspective = "ORTHO"
            space.region_3d.view_location = (0, -1.8, 0.95)
            space.region_3d.view_distance = 5.6
            space.region_3d.view_rotation = Vector((-4, 5, -1.3)).to_track_quat("-Z", "Y")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(output.resolve()), compress=True):
        raise RuntimeError("failed to save the library")


def verify(paths, directory):
    if len(bpy.data.objects) != 1 or len(bpy.data.actions) != len(paths):
        raise ValueError("unexpected library contents")
    obj = bpy.data.objects["Motion Forge"]
    if obj.animation_data.action.name != f"{len(paths):02} sequence":
        raise ValueError("expected the continuous example on opening")
    scene = bpy.context.scene
    if scene.frame_start != 1 or scene.frame_end != 513:
        raise ValueError("sequence playback range changed")
    for i, path in enumerate(paths, 1):
        action = bpy.data.actions[f"{i:02} {path.stem}"]
        if not action.use_fake_user or not action.use_frame_range or action.frame_start != 1:
            raise ValueError("missing action retention or timeline")
        obj.animation_data.action = action
        scene.frame_end = int(action.frame_end)
        audit(obj, directory / (path.stem + ".json"))


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("requires background mode")
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--blend", type=Path)
    group.add_argument("--audit", type=Path)
    parser.add_argument("bvhs", type=Path, nargs="+")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if args.blend:
        create(args.bvhs, args.blend)
    else:
        verify(args.bvhs, args.audit)
