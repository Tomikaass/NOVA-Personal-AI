"""Bounded Blender operations for NOVA Character Studio."""
from __future__ import annotations
import json, re, subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"assets/3d/nova_cortana/NOVA_CORTANA_CORTANA_FINAL_SOURCE_V22.blend"
RUNS=ROOT/"assets/3d/nova_cortana/character_studio_runs"
BLENDER=Path(__import__("os").environ.get("NOVA_BLENDER_PATH", "blender"))
RUN_RE=re.compile(r"^cortana_baseline_\d{8}_\d{6}$")

class CharacterStudioError(RuntimeError): pass

class CharacterStudioBridge:
    def __init__(self, blender: Path|None=None, timeout: int=240):
        self.blender=Path(blender) if blender else BLENDER
        if not 30 <= int(timeout) <= 300: raise ValueError("timeout must be 30–300 seconds")
        self.timeout=int(timeout)

    def status(self)->dict[str,Any]:
        return {"available":self.blender.is_file() and SOURCE.is_file(),
                "blender":str(self.blender) if self.blender.is_file() else None,
                "source_exists":SOURCE.is_file(),"active_avatar_modified":False,
                "supported_operations":["baseline_preview"],"autonomous_execution":False}

    @staticmethod
    def _script(run_dir:Path)->str:
        source=str(SOURCE); output=str(run_dir)
        return f'''import bpy,json
from pathlib import Path
from mathutils import Vector
source=Path({source!r}); run=Path({output!r})
if not source.is_file(): raise RuntimeError("Cortana source missing")
run.mkdir(parents=True,exist_ok=False)
bpy.ops.wm.open_mainfile(filepath=str(source))
scene=bpy.context.scene
body=bpy.data.objects.get("NOVA_CORTANA_MPFb_Body")
rig=bpy.data.objects.get("NOVA_CORTANA_MPFb_Body.rig")
if body is None or rig is None: raise RuntimeError("Required Cortana body/rig missing")
rig.data.pose_position="REST"
scene.render.engine="BLENDER_EEVEE"
scene.render.resolution_x=720; scene.render.resolution_y=960
scene.render.resolution_percentage=100
scene.render.image_settings.file_format="PNG"
scene.render.image_settings.color_mode="RGBA"
views={{
 "front":((0.0,-4.0,0.82),(0.0,0.0,0.82),2.05),
 "side":((4.0,0.0,0.82),(0.0,0.0,0.82),2.05),
 "back":((0.0,4.0,0.82),(0.0,0.0,0.82),2.05),
 "face":((0.0,-1.7,1.48),(0.0,0.0,1.48),0.62),
}}
for name,(loc,target,scale) in views.items():
 data=bpy.data.cameras.new("NOVA_CS_"+name+"_Camera")
 cam=bpy.data.objects.new("NOVA_CS_"+name+"_Camera",data); scene.collection.objects.link(cam)
 cam.location=loc
 cam.rotation_euler=(Vector(target)-Vector(loc)).to_track_quat("-Z","Y").to_euler()
 data.type="ORTHO"; data.ortho_scale=scale; scene.camera=cam
 scene.render.filepath=str(run/(name+".png")); bpy.ops.render.render(write_still=True)
 print("RENDERED",name)
keys=body.data.shape_keys.key_blocks if body.data.shape_keys else []
report={{"source":str(source),"run_dir":str(run),"blender":bpy.app.version_string,
 "body":body.name,"body_dimensions":[round(v,4) for v in body.dimensions],
 "shape_key_count":len(keys),"shape_keys":[k.name for k in keys],
 "armature":rig.name,"bone_count":len(rig.data.bones),
 "mesh_objects":[o.name for o in bpy.data.objects if o.type=="MESH"],
 "views":list(views),"active_avatar_modified":False}}
(run/"inspection.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
bpy.ops.wm.save_as_mainfile(filepath=str(run/"CORTANA_BASELINE.blend"))
print("CHARACTER_STUDIO_REPORT",json.dumps({{k:v for k,v in report.items() if k!="shape_keys"}}))
'''

    def create_baseline_preview(self, *, approved:bool=False)->dict[str,Any]:
        if approved is not True: raise PermissionError("Explicit user approval required.")
        if not self.blender.is_file(): raise CharacterStudioError("Blender executable missing.")
        if not SOURCE.is_file(): raise CharacterStudioError("Cortana source scene missing.")
        RUNS.mkdir(parents=True,exist_ok=True)
        run_id=datetime.now().strftime("cortana_baseline_%Y%m%d_%H%M%S")
        if not RUN_RE.fullmatch(run_id): raise CharacterStudioError("Invalid run ID.")
        run_dir=RUNS/run_id
        if run_dir.exists(): raise CharacterStudioError("Refusing to overwrite an existing run.")
        script_path=RUNS/(run_id+"_runner.py")
        script_path.write_text(self._script(run_dir),encoding="utf-8")
        try:
            proc=subprocess.run([str(self.blender),"--background","--python",str(script_path)],
                cwd=str(ROOT),capture_output=True,text=True,encoding="utf-8",
                errors="replace",timeout=self.timeout,check=False,shell=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise CharacterStudioError(f"Blender execution failed: {exc}") from exc
        log=((proc.stdout or "")+"\n"+(proc.stderr or ""))[-6000:]
        if proc.returncode!=0: raise CharacterStudioError(f"Blender exit {proc.returncode}: {log}")
        expected=["front.png","side.png","back.png","face.png","inspection.json","CORTANA_BASELINE.blend"]
        missing=[n for n in expected if not (run_dir/n).is_file() or (run_dir/n).stat().st_size==0]
        if missing: raise CharacterStudioError("Missing outputs: "+", ".join(missing))
        report=json.loads((run_dir/"inspection.json").read_text(encoding="utf-8"))
        script_path.unlink(missing_ok=True)
        return {"ok":True,"run_id":run_id,
            "files":[str((run_dir/n).relative_to(ROOT)) for n in expected],
            "shape_key_count":report["shape_key_count"],"bone_count":report["bone_count"],
            "views":report["views"],"active_avatar_modified":False,"log":log[-1800:]}
