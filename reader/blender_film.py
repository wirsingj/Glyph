"""Trusted background Blender renderer for a validated, bounded stage plan.

Run: blender --background --factory-startup --python-exit-code 1 --python reader/blender_film.py --
     --plan HOST_PLAN_PATH --outdir HOST_OUTPUT_DIRECTORY [--preview] [--render]
No received code, asset URL, script, plugin or file path is executed or loaded.
Supported puppets/settings are deliberately limited; action order is plan data.
"""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reader.film_plan import load_plan, sample_plan


def color(value):
    values = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values) + (1,)


MATERIALS = {}


def material(hex_color):
    if hex_color not in MATERIALS:
        item = bpy.data.materials.new(hex_color)
        item.diffuse_color = color(hex_color)
        item.roughness = .9
        MATERIALS[hex_color] = item
    return MATERIALS[hex_color]


def finish(obj, name, hex_color, parent=None):
    obj.name = name
    obj.data.materials.append(material(hex_color))
    obj.color = color(hex_color)
    if parent:
        obj.parent = parent
    return obj


def empty(name):
    obj = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(obj)
    return obj


def cube(name, location, scale, hex_color, bevel=.04, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = finish(bpy.context.object, name, hex_color, parent)
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = obj.modifiers.new("Soft paper edges", "BEVEL")
        mod.width = bevel
        mod.segments = 2
        obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
    return obj


def oval(name, location, scale, hex_color, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=1, location=location)
    obj = finish(bpy.context.object, name, hex_color, parent)
    obj.scale = scale
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def paper(name, points, y, depth, hex_color, parent=None, bevel=.025):
    n = len(points)
    vertices = [(x, y - depth / 2, z) for x, z in points] + [(x, y + depth / 2, z) for x, z in points]
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, n * 2))]
    faces += [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    finish(obj, name, hex_color, parent)
    if bevel:
        mod = obj.modifiers.new("Cut edge", "BEVEL")
        mod.width = bevel
        mod.segments = 2
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def segment(name, radius, hex_color):
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=radius, depth=1)
    obj = finish(bpy.context.object, name, hex_color)
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def position_segment(obj, start, end):
    start, end = Vector(start), Vector(end)
    delta = end - start
    obj.location = (start + end) * .5
    obj.rotation_euler = delta.to_track_quat("Z", "Y").to_euler()
    obj.scale.z = max(.001, delta.length)


def ring(name, hex_color):
    bpy.ops.mesh.primitive_torus_add(major_radius=.073, minor_radius=.018,
                                    major_segments=16, minor_segments=6)
    obj = finish(bpy.context.object, name, hex_color)
    obj.rotation_euler.x = math.pi / 2
    return obj


def smooth(a, b, value):
    amount = min(1, max(0, (value - a) / (b - a)))
    return amount * amount * (3 - 2 * amount)


def mix(a, b, amount):
    return a + (b - a) * amount


def lerp_point(a, b, amount):
    return tuple(mix(x, y, amount) for x, y in zip(a, b))


def text_object(name, body, size, location, hex_color, parent=None, align="LEFT"):
    curve = bpy.data.curves.new(name, "FONT")
    curve.body = body
    curve.size = size
    curve.align_x = align
    curve.align_y = "CENTER"
    curve.space_line = 1.15
    curve.extrude = .001
    font_path = Path("C:/Windows/Fonts/georgia.ttf")
    if font_path.is_file():
        curve.font = bpy.data.fonts.load(str(font_path), check_existing=True)
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    finish(obj, name, hex_color, parent)
    obj.location = location
    return obj




class Actor:
    def __init__(self, data):
        self.id = data["id"]
        self.dwarf = data["kind"] == "dwarf"
        self.color = data
        self.head = empty(self.id + " head")
        self.torso = empty(self.id + " torso")
        coat = data["coat"]
        skin = data["skin"]
        hair = data["hair"]
        if self.dwarf:
            outline = [(-.42,0),(-.45,.8),(-.28,1.03),(.28,1.03),(.45,.8),(.42,0)]
        else:
            outline = [(-.44,-.30),(-.24,.83),(-.22,1.05),(.22,1.05),(.24,.83),(.44,-.30)]
        paper(self.id + " coat", outline, 0, .30, coat, self.torso)
        paper(self.id + " linen front", [(-.11,.3),(-.10,.92),(.10,.92),(.11,.3)], -.18, .025,
              "#D6C6AA", self.torso, .008)
        cube(self.id + " belt", (0,-.19,.15), (.84 if self.dwarf else .57,.05,.1), "#5B453A", .01, self.torso)
        cube(self.id + " buckle", (0,-.23,.15), (.10,.035,.10), "#B79A63", .01, self.torso)
        for z in (.42,.62,.80):
            oval(self.id + " coat button", (.15,-.20,z), (.022,.018,.022), "#BD9D6D", self.torso)

        face = [(-.27,-.32),(-.35,-.06),(-.33,.24),(-.18,.46),(.08,.48),(.25,.31),
                (.25,.13),(.39,.01),(.27,-.06),(.28,-.22),(.13,-.38),(-.08,-.42)]
        paper(self.id + " face profile", face, -.035, .24, skin, self.head, .055)
        paper(self.id + " hair", [(-.34,-.17),(-.42,.04),(-.40,.28),(-.25,.52),(.07,.57),
                                  (.25,.40),(.07,.36),(-.11,.40),(-.20,.22),(-.22,-.20)], .045, .25,
              hair, self.head, .045)
        if self.dwarf:
            paper(self.id + " beard", [(-.32,-.02),(-.22,-.13),(-.02,-.20),(.24,-.10),(.30,-.25),
                                      (.18,-.51),(.02,-.65),(-.20,-.59),(-.34,-.36)], -.17, .15,
                  hair, self.head, .04)
            for index in range(5):
                strand = oval(self.id + " beard braid", (-.20 + index * .08,-.27,-.36 - .08*math.sin(index)),
                              (.05,.04,.17), "#67493B", self.head)
                strand.rotation_euler.y = -.1 + index*.05
            oval(self.id + " moustache", (.16,-.25,-.08), (.14,.035,.045), "#5A4035", self.head)
        else:
            paper(self.id + " long hair", [(-.35,.24),(-.28,-.08),(-.25,-.39),(-.10,-.83),
                                           (-.40,-.74),(-.54,-.39),(-.48,.07)], .08, .20,
                  hair, self.head, .035)
            paper(self.id + " pointed ear", [(-.27,.03),(-.57,.31),(-.42,-.03)], -.19, .05,
                  skin, self.head, .018)
            oval(self.id + " hair clasp", (-.32,-.235,-.02), (.045,.02,.045), "#C6A66D", self.head)
        self.eye = oval(self.id + " eye", (.145,-.183,.16), (.032,.021,.045), "#302B32", self.head)
        self.mouth = oval(self.id + " mouth", (.278,-.18,-.13), (.029,.022,.012), "#8E5B54", self.head)
        oval(self.id + " cheek", (.01,-.181,-.035), (.075,.015,.04), "#C98A77", self.head)
        self.neck = segment(self.id + " neck", .11, skin)
        self.arms = []
        self.hands = []
        for index in range(2):
            upper = segment(self.id + f" upper arm {index}", .115 if self.dwarf else .09, coat)
            lower = segment(self.id + f" forearm {index}", .085 if self.dwarf else .065, coat)
            hand = oval(self.id + f" hand {index}", (0,0,0), (.105,.075,.105), skin)
            self.arms.append((upper,lower))
            self.hands.append(hand)
        self.ring = ring(self.id + " ring", data["ring_color"])
        self.ring.hide_render = not data["wear_ring"]
        self.legs = []
        for index in range(2):
            upper = segment(self.id + f" upper leg {index}", .13 if self.dwarf else .09, "#554A46")
            lower = segment(self.id + f" lower leg {index}", .11 if self.dwarf else .07, "#554A46")
            foot = oval(self.id + f" boot {index}", (0,0,0), (.20,.17,.11), "#3E3538")
            self.legs.append((upper,lower,foot))

    def pose(self, time, state, hold, speaking):
        x, walk = state["x"], state["walk"]
        phase = time*math.tau*1.35
        bob = .025*abs(math.sin(phase))*walk
        head_z = (2.22 if self.dwarf else 3.06) + state["dz"] + bob
        head_x = x + state["dx"]
        hip_z = max(.5, (.84 if self.dwarf else 1.00)+min(0,state["dz"])*.32)
        shoulder_z = head_z-(.55 if self.dwarf else .62)
        shoulder_x = mix(x,head_x,.5)
        self.torso.location = (x,-.02,hip_z)
        self.torso.scale.z = max(.5,shoulder_z-hip_z)
        self.torso.rotation_euler.y = math.atan2(shoulder_x-x,max(.4,shoulder_z-hip_z))
        sign = 1 if state["facing"] == "right" else -1
        self.head.location = (head_x,-.07+state["depth"],head_z)
        self.head.scale.x = sign
        self.head.rotation_euler.y = state["tilt"] + .025*math.sin(time*3.4)*speaking
        self.eye.scale.z = .008 if state["closed"] else .045
        self.mouth.scale.z = .012+abs(math.sin(time*8.2))*.020*speaking
        position_segment(self.neck,(shoulder_x,0,shoulder_z),(head_x,0,head_z-.28))
        for index,(upper,lower,foot) in enumerate(self.legs):
            lateral = (-.17 if index == 0 else .17)*(1 if self.dwarf else .8)
            cycle = phase+math.pi*index
            step = math.sin(cycle)*.18*walk
            lift = max(0,math.cos(cycle))*.16*walk
            hip = (x+lateral,.02,hip_z+.05)
            knee = (x+lateral+step*.5,-.015,.42+lift*.3)
            ankle = (x+lateral+step,-.04,.13+lift)
            position_segment(upper,hip,knee)
            position_segment(lower,knee,ankle)
            foot.location = (ankle[0]+sign*.065*walk,-.06,ankle[2]-.025)
            foot.rotation_euler.y = -.12*math.cos(cycle)*walk
        for index,(upper,lower) in enumerate(self.arms):
            lateral = -.32 if index == 0 else .32
            shoulder = (shoulder_x+lateral*.7,-.04 if index else .10,shoulder_z-.05)
            free = (x+lateral+.17*math.sin(phase+index*math.pi)*walk,-.12,shoulder_z-.69)
            amount, side = 0, (-1 if self.id == "a" else 1)
            joined = free
            if hold:
                side = hold["side"]
                inner = index == (1 if side == -1 else 0)
                if inner or hold["hands"] == "both":
                    amount = hold["inner_amount"] if inner else hold["outer_amount"]
                    joined = (hold["center"]+side*.075,-.57 if inner else -.36,
                              hold["height"]+(0 if inner else .14)+bob)
            hand = lerp_point(free,joined,amount)
            elbow = ((shoulder[0]+hand[0])*.5+side*.10*amount,
                     min(shoulder[1],hand[1])-.025,(shoulder[2]+hand[2])*.5-.10)
            position_segment(upper,shoulder,elbow)
            position_segment(lower,elbow,hand)
            self.hands[index].location = hand
            if index == self.ring_hand:
                self.ring.location = (hand[0],hand[1]-.065,hand[2]+.025)


def make_stage(plan):
    settings = plan["setting"]
    palette = settings["palette"]
    cube("Backdrop",(0,4.5,3),(20,.12,11),palette["sky"],0)
    paper("Layered hills",[(-9,-.2),(-9,1.6),(-7,2.2),(-5,1.7),(-3,2),(-1,1.5),
                            (2,1.7),(4,2.4),(7,1.8),(9,2.1),(9,-.2)],3.8,.12,palette["hills"])
    bpy.ops.mesh.primitive_cylinder_add(vertices=80,radius=6.1,depth=.19,location=(0,.3,-.13))
    base = finish(bpy.context.object,"Miniature stage",palette["ground"])
    base.scale.y = .55
    cube("Path",(1.6,.5,-.005),(5.8,1.05,.02),palette["path"],.12)
    if settings["wall"]:
        for row in range(3):
            for index in range(10):
                x = -3.6+index*.66+(row%2)*.28
                cube(f"Wall stone {row}-{index}",(x,1.23,.23+row*.38),(.62,.42,.34),palette["wall"],.055)
        cube("Wall cap",(-.45,1.23,1.28),(6.7,.52,.12),palette["wall"],.04)
    if settings["lanterns"]:
        for index,x in enumerate((2.75,3.65,4.5,5.25)):
            stem = segment(f"Lantern pole {index}",.025,palette["hills"])
            position_segment(stem,(x,2.7,0),(x,2.7,2.9+.12*math.sin(index)))
            z = 2.45+.16*math.sin(index)
            oval(f"Lantern {index}",(x,2.5,z),(.14,.11,.20),palette["lantern"])
            cube(f"Lantern cap {index}",(x,2.5,z+.2),(.21,.18,.04),palette["hills"],.01)
    if settings["herbs"]:
        for i in range(3):
            for j in range(4):
                root = empty(f"Sprig {i}-{j}")
                root.location = (2.05+i*.35+.12*math.sin(j),-.12+j*.18,.05)
                for k,angle in enumerate((-.6,.15,.65)):
                    leaf = paper(f"Leaf {i}-{j}-{k}",[(0,0),(-.075,.19),(0,.43),(.075,.21)],
                                 0,.025,palette["foliage"],root,.008)
                    leaf.rotation_euler.y = angle
                    leaf.rotation_euler.z = (j-1.5)*.25


def setup(plan):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = plan["resolution"]["width"]
    scene.render.resolution_y = plan["resolution"]["height"]
    scene.render.resolution_percentage = 100
    scene.render.fps = plan["fps"]
    scene.frame_start,scene.frame_end = 1,round(plan["duration_seconds"]*plan["fps"])
    scene.world.color = color(plan["setting"]["palette"]["sky"])[:3]
    scene.display.shading.light = "STUDIO"
    scene.display.shading.studiolight_rotate_z = .45
    scene.display.shading.studio_light = "paint.sl"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.background_type = "WORLD"
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = "BOTH"
    scene.display.shading.curvature_ridge_factor = 1.2
    scene.display.shading.curvature_valley_factor = 1.0
    scene.display.render_aa = "16"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    make_stage(plan)
    actors = {data["id"]: Actor(data) for data in plan["actors"]}
    by_id = {data["id"]:data for data in plan["actors"]}
    for ident,actor in actors.items():
        other = by_id["b" if ident == "a" else "a"]
        actor.ring_hand = 1 if by_id[ident]["start_x"] < other["start_x"] else 0
    bpy.ops.object.camera_add(location=(0,-20,7.4))
    camera = bpy.context.object
    camera.name, camera.data.type = "Stage camera", "ORTHO"
    scene.camera = camera
    title = text_object("Title",plan["title"],.21,(-4.65,2.48,-10),"#EDDBC1",camera)
    subtitle = text_object("Subtitle",plan["subtitle"],.085,(-4.64,2.13,-10),"#C6B69F",camera)
    caption = text_object("Caption","",.205,(0,-2.4,-10),"#F0DFC4",camera,"CENTER")
    caption.data.space_line = 1.13
    band = cube("Caption strip",(0,-2.4,-10.03),(10.4,.88,.015),"#393342",0,camera)
    spark = paper("Optional spark",[(0,1),(.26,.26),(.89,0),(.26,-.26),
                                     (0,-1),(-.26,-.26),(-.89,0),(-.26,.26)],0,.20,"#FFFFFF",bevel=.01)
    spark.scale = (0,0,0)
    return scene,camera,actors,title,subtitle,caption,band,spark


def animate(plan, components):
    scene,camera,actors,title,subtitle,caption,band,spark = components
    actor_data = {data["id"]:data for data in plan["actors"]}
    def update(scene, *_):
        sampled = sample_plan(plan,(scene.frame_current-1)/plan["fps"])
        time,states = sampled["time"],sampled["actors"]
        for state in states.values():
            state.update(dx=0,dz=0,tilt=0,depth=0,closed=False)
        holds, speaker, words, spark_event = {},None,"",None
        spark.scale = (0,0,0)
        for event in sampled["events"]:
            kind,amount = event["type"],event["amount"]
            if kind == "caption":
                speaker = event["actor"]
                words = actor_data[speaker]["name"]+"\n"+event["text"]
            elif kind == "lean":
                state = states[event["actor"]]
                state.update(dx=event["dx"]*amount,dz=event["dz"]*amount,tilt=event["tilt"]*amount)
            elif kind in ("forehead","kiss","hold"):
                left,right = sorted(event["actors"],key=lambda ident: states[ident]["x"])
                center = (states[left]["x"]+states[right]["x"])/2
                base_heights = {ident:2.22 if actor_data[ident]["kind"] == "dwarf" else 3.06 for ident in event["actors"]}
                if kind == "hold":
                    for ident,side in ((left,-1),(right,1)):
                        holds[ident] = dict(inner_amount=event["inner_amount"],outer_amount=event["outer_amount"],side=side,center=center,
                                            height=min(base_heights.values())-.68,hands=event["hands"])
                else:
                    for ident,side in ((left,-1),(right,1)):
                        state = states[ident]
                        offset = .355 if kind == "forehead" else .292
                        state["dx"] = (center+side*offset-state["x"])*amount
                        state["dz"] = (min(base_heights.values())+.13-base_heights[ident])*amount
                        state["tilt"] = -side*(.61 if kind == "forehead" else -.12)*amount
                        state["facing"] = "right" if side == -1 else "left"
                        state["closed"] = amount > .75
                        state["depth"] = side*.055*amount if kind == "kiss" else 0
            elif kind in ("spark","spark_between_rings"):
                spark_event = event
        for ident,actor in actors.items():
            actor.pose(time,states[ident],holds.get(ident),int(speaker == ident))
        if spark_event:
            event = spark_event
            phase = (time-event["start"])/(event["end"]-event["start"])
            size = event["size"]*math.sin(math.pi*phase)
            spark.scale = (size,size,size)
            if event["type"] == "spark_between_rings":
                bpy.context.view_layer.update()
                first,second = (actors[ident].ring.matrix_world.translation for ident in event["actors"])
                # Match the real posed ring centers, with depth clearance only.
                spark.location = (first+second)*.5 + Vector((0,-.155,0))
            else:
                spark.location = (event["x"],-.79,event["z"])
            spark.data.materials[0] = material(event["color"])
        key = sampled["camera"]
        camera.location = (key["x"],-20,7.4)
        target = Vector((key["x"],.3,key["look_height"]))
        camera.rotation_euler = (target-camera.location).to_track_quat("-Z","Y").to_euler()
        camera.data.ortho_scale = key["scale"]
        scale = key["scale"]/10.4
        title.location.x,title.location.y = -4.65*scale,2.48*scale
        subtitle.location.x,subtitle.location.y = -4.64*scale,2.13*scale
        caption.location.y = -2.4*scale
        band.location.y,band.scale.x = caption.location.y,scale
        caption.data.body = words
        caption.hide_render = band.hide_render = not words
        bpy.context.view_layer.update()
    bpy.app.handlers.frame_change_pre.clear()
    bpy.app.handlers.frame_change_pre.append(update)
    update(scene)
    return update


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan",type=Path,required=True)
    parser.add_argument("--outdir",type=Path,required=True)
    parser.add_argument("--preview",action="store_true")
    parser.add_argument("--render",action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    source = args.plan.resolve()
    plan = load_plan(source)
    outdir = args.outdir.resolve()
    outdir.mkdir(parents=True,exist_ok=True)
    components = setup(plan)
    update = animate(plan,components)
    scene = components[0]
    if args.preview:
        scene.render.image_settings.media_type = "IMAGE"
        scene.render.image_settings.file_format = "PNG"
        for index in range(5):
            frame = 1+round((scene.frame_end-1)*index/4)
            scene.frame_set(frame)
            update(scene)
            scene.render.filepath = str(outdir/f"preview-{frame:04d}.png")
            bpy.ops.render.render(write_still=True)
    if args.render:
        scene.render.image_settings.media_type = "VIDEO"
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
        scene.render.ffmpeg.ffmpeg_preset = "GOOD"
        scene.render.ffmpeg.audio_codec = "NONE"
        scene.render.filepath = str(outdir/"realization.mp4")
        scene.frame_set(1)
        bpy.ops.render.render(animation=True)
    evidence = {"plan_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),
                "schema":plan["schema"],"blender":bpy.app.version_string,"engine":scene.render.engine,
                "fps":plan["fps"],"frames":scene.frame_end,"resolution":plan["resolution"],
                "audio":"none; literal captions when supplied", "event_types":[e["type"] for e in plan["events"]],
                "render_requested":args.render,"preview_requested":args.preview,
                "limits":"Bounded two-puppet stage adapter, not unrestricted video generation."}
    (outdir/"render-evidence.json").write_text(json.dumps(evidence,indent=2),encoding="utf-8")
    print("GLYPH_STAGE_EVIDENCE",json.dumps(evidence))


if __name__ == "__main__":
    main()
