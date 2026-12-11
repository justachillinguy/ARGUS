"""Render the ARGUS mechanical eye. See scripts/render-assets/render_iris.sh."""
import math
from pathlib import Path
import random
import sys

import bpy
from mathutils import Vector

output = Path(sys.argv[sys.argv.index("--") + 1])
output.mkdir(parents=True, exist_ok=True)
static_only = "--static" in sys.argv
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE_NEXT"
scene.eevee.taa_render_samples = 8
scene.render.resolution_x = 760
scene.render.resolution_y = 400
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.fps = 12
scene.world.use_nodes = True
scene.world.node_tree.nodes.get("Background").inputs["Color"].default_value = (.0015, .0017, .0028, 1)
scene.view_settings.view_transform = "AgX"


def metal(name, color, roughness, emission=0):
    surface = bpy.data.materials.new(name)
    surface.diffuse_color = (*color, 1)
    surface.use_nodes = True
    shader = surface.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = 0.8 if not emission else 0.4
    shader.inputs["Emission Color"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = emission
    return surface


def orbit(name, radius, width, material, *, z=0, start=0, sweep=math.tau, parent=None):
    points = 90 if sweep > 3 else 32
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = width
    curve.bevel_resolution = 2
    spline = curve.splines.new("POLY")
    spline.points.add(points)
    for i, point in enumerate(spline.points):
        angle = start + i / points * sweep
        point.co = (math.cos(angle) * radius, math.sin(angle) * radius, z, 1)
    obj = bpy.data.objects.new(name, curve)
    scene.collection.objects.link(obj)
    curve.materials.append(material)
    obj.parent = parent
    return obj


def wire(name, points, thickness, material, closed=False):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = thickness
    curve.bevel_resolution = 2
    line = curve.splines.new("POLY")
    line.points.add(len(points) - 1)
    for point, xyz in zip(line.points, points):
        point.co = (*xyz, 1)
    line.use_cyclic_u = closed
    obj = bpy.data.objects.new(name, curve)
    scene.collection.objects.link(obj)
    curve.materials.append(material)
    return obj


def disk(name, radius, depth, z, material, x=0, y=0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius, depth=depth, location=(x, y, z))
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(material)
    return obj


def light(name, location, color, energy, size):
    data = bpy.data.lights.new(name, "AREA")
    data.color = color
    data.energy = energy
    data.shape = "DISK"
    data.size = size
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (-obj.location).to_track_quat("-Z", "Y").to_euler()


graphite = metal("Graphite steel", (0.055, 0.062, 0.074), 0.29)
silver = metal("Brushed nickel", (0.26, 0.31, 0.39), 0.31)
shadow = metal("Obsidian", (0.012, 0.013, 0.02), 0.43)
ember = metal("Ember illumination", (1, 0.13, 0.025), 0.26, 1.8)
amber = metal("Amber illumination", (1, 0.38, 0.075), 0.22, 1.7)
crimson = metal("Crimson illumination", (1, 0.012, 0.062), 0.3, 1.15)
trace = metal("Evidence connection", (0.27, 0.12, 0.11), 0.55, 0.35)

# An almond-shaped housing follows the silhouette of the ARGUS mark.
angles = [step / 120 * math.tau for step in range(120)]
for length, height, z, width, material in [
    (3.15, 1.46, 0.00, 0.09, graphite),
    (3.10, 1.41, 0.095, 0.027, silver),
    (2.98, 1.34, 0.13, 0.016, crimson),
]:
    lens = [(length * math.cos(a), height * math.sin(a) * (0.65 + 0.35 * abs(math.sin(a))), z) for a in angles]
    wire("Eye housing", lens, width, material, closed=True)

for radius, width, z, material in [
    (1.42, 0.065, .10, graphite), (1.31, 0.051, .19, silver), (1.22, 0.026, .18, crimson),
    (1.09, 0.034, .16, graphite), (.62, 0.017, .22, ember), (.32, 0.022, .25, amber),
]:
    orbit("Iris bezel", radius, width, material, z=z)
disk("Recess", 1.16, .08, .03, shadow)
disk("Optical core", .29, .10, .2, shadow)

ring = bpy.data.objects.new("Rotating sensor carrier", None)
scene.collection.objects.link(ring)
for segment in range(12):
    a = segment / 12 * math.tau
    orbit("Carrier rail", 1.53, .036, silver, start=a + .06, sweep=.37, z=.19, parent=ring)
    orbit("Carrier light", 1.55, .013, amber if segment % 4 == 0 else crimson,
          start=a + .08, sweep=.08, z=.23, parent=ring)
    orbit("Machined iris blade", .89, .042, graphite, start=a + .1, sweep=.42, z=.20, parent=ring)
    for r, tail in [(1.74, .1), (1.87, .04)]:
        wire("Graduation", [(r * math.cos(a), r * math.sin(a), .15),
                             ((r + tail) * math.cos(a), (r + tail) * math.sin(a), .15)], .014, silver)

random.seed(64)
for index, angle in enumerate([.21, .46, .8, 1.51, 2.1, 2.61, 3.06, 3.57, 4.2, 4.68, 5.3, 5.78]):
    r = 2.38
    elbow = (r * math.cos(angle), r * math.sin(angle), -.04)
    direction = 1 if elbow[0] > 0 else -1
    end = (elbow[0] + direction * random.uniform(.26, .82), elbow[1], -.04)
    wire("Evidence connection", [(1.79 * math.cos(angle), 1.79 * math.sin(angle), -.04), elbow, end], .011, trace)
    disk("Evidence point", .027, .018, -.025, amber if index % 4 == 0 else trace, end[0], end[1])

disk("Optical center", .083, .025, .26, ember)
light("Soft key", (-2.5, 3, 4.7), (.63, .76, 1), 550, 4)
light("Crimson rim", (-3, -2.2, 2.3), (1, .085, .17), 325, 2.0)
light("Amber rim", (3, .7, 3.1), (1, .43, .12), 530, 1.8)
bpy.ops.object.camera_add(location=(0, -3.2, 11.6))
scene.camera = bpy.context.object
scene.camera.rotation_euler = (Vector((0, 0, .09)) - scene.camera.location).to_track_quat("-Z", "Y").to_euler()
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = 8.3

for frame in ([7] if static_only else range(24)):
    phase = frame * math.tau / 24
    ring.rotation_euler.z = phase / 3
    for material, floor, amplitude, offset in [(crimson, .66, .72, 0), (ember, .86, 1.08, .64), (amber, .36, 1.35, 1.25)]:
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Emission Strength"].default_value = floor + amplitude * (.5 + .5 * math.sin(phase - offset))
    scene.render.filepath = str(output / f"iris-{frame:03}.png")
    bpy.ops.render.render(write_still=True)
