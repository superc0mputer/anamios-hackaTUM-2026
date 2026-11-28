"""Decal materials for visible signs on the face (used by build_scene.py): sweat beads and tear tracks.

VIPSigns.cpp puts these decals on the patient's forehead, upper lip and cheeks and sets their
"Strength" (0 to 1). They only change the surface shape (normal), not the skin colour, so
they work on any skin tone. Textures come from make_textures.py (our own images).
"""
import os

import unreal

MATERIALS = "/Game/Patient/Materials"
TEXTURES = "/Game/Patient/Textures"
TEXTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "textures")

lib = unreal.EditorAssetLibrary
edit = unreal.MaterialEditingLibrary


def log(message):
    unreal.log_warning("VIP: " + str(message))


def _texture(name, normal):
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", os.path.join(TEXTURE_DIR, name + ".png"))
    task.set_editor_property("destination_path", TEXTURES)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", False)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    path = "%s/%s" % (TEXTURES, name)
    if not lib.does_asset_exist(path):
        raise RuntimeError("could not import " + name)
    texture = lib.load_asset(path)
    if normal:
        texture.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
        texture.set_editor_property("srgb", False)
    else:
        texture.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_GRAYSCALE)
        texture.set_editor_property("srgb", False)
    lib.save_loaded_asset(texture)
    return texture


def _decal(name, normal_tex, mask_tex, roughness, normal_strength):
    path = "%s/%s" % (MATERIALS, name)
    if lib.does_asset_exist(path):
        lib.delete_asset(path)  # rebuilt every time, so changes here take effect
    material = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, MATERIALS, unreal.Material, unreal.MaterialFactoryNew())
    material.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)  # before the domain, which needs it
    material.set_editor_property("material_domain", unreal.MaterialDomain.MD_DEFERRED_DECAL)

    mask = edit.create_material_expression(material, unreal.MaterialExpressionTextureSample, -700, 200)
    mask.set_editor_property("texture", mask_tex)
    mask.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE)
    strength = edit.create_material_expression(material, unreal.MaterialExpressionScalarParameter, -700, 420)
    strength.set_editor_property("parameter_name", "Strength")
    strength.set_editor_property("default_value", 1.0)
    opacity = edit.create_material_expression(material, unreal.MaterialExpressionMultiply, -350, 260)
    edit.connect_material_expressions(mask, "R", opacity, "A")
    edit.connect_material_expressions(strength, "", opacity, "B")
    edit.connect_material_property(opacity, "", unreal.MaterialProperty.MP_OPACITY)

    normal = edit.create_material_expression(material, unreal.MaterialExpressionTextureSample, -700, -150)
    normal.set_editor_property("texture", normal_tex)
    normal.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    # normal_strength < 1 blends towards a flat normal (0, 0, 1)
    flat = edit.create_material_expression(material, unreal.MaterialExpressionConstant3Vector, -550, -300)
    flat.set_editor_property("constant", unreal.LinearColor(0.0, 0.0, 1.0, 1.0))
    amount = edit.create_material_expression(material, unreal.MaterialExpressionConstant, -550, 0)
    amount.set_editor_property("r", normal_strength)
    blend = edit.create_material_expression(material, unreal.MaterialExpressionLinearInterpolate, -350, -150)
    edit.connect_material_expressions(flat, "", blend, "A")
    edit.connect_material_expressions(normal, "RGB", blend, "B")
    edit.connect_material_expressions(amount, "", blend, "Alpha")
    edit.connect_material_property(blend, "", unreal.MaterialProperty.MP_NORMAL)

    if roughness is not None:
        rough = edit.create_material_expression(material, unreal.MaterialExpressionConstant, -350, 80)
        rough.set_editor_property("r", roughness)
        edit.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

    edit.recompile_material(material)
    lib.save_loaded_asset(material)
    log("decal material " + name)
    return material


def _tint_decal(name, default_mask):
    """A colour decal ("Color", "Strength", "Mask") that blends the skin towards Color. Only base colour
    is connected, so the skin keeps its own roughness and normals. (Modulate, which would multiply the
    skin colour, renders as a white glow on the face in UE 5.8.) VIPSigns keeps Strength low."""
    path = "%s/%s" % (MATERIALS, name)
    if lib.does_asset_exist(path):
        lib.delete_asset(path)
    material = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, MATERIALS, unreal.Material, unreal.MaterialFactoryNew())
    material.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    material.set_editor_property("material_domain", unreal.MaterialDomain.MD_DEFERRED_DECAL)

    mask = edit.create_material_expression(material, unreal.MaterialExpressionTextureSampleParameter2D, -700, 200)
    mask.set_editor_property("parameter_name", "Mask")
    mask.set_editor_property("texture", default_mask)
    mask.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE)
    strength = edit.create_material_expression(material, unreal.MaterialExpressionScalarParameter, -700, 420)
    strength.set_editor_property("parameter_name", "Strength")
    strength.set_editor_property("default_value", 1.0)
    opacity = edit.create_material_expression(material, unreal.MaterialExpressionMultiply, -350, 260)
    edit.connect_material_expressions(mask, "R", opacity, "A")
    edit.connect_material_expressions(strength, "", opacity, "B")
    edit.connect_material_property(opacity, "", unreal.MaterialProperty.MP_OPACITY)

    color = edit.create_material_expression(material, unreal.MaterialExpressionVectorParameter, -700, -100)
    color.set_editor_property("parameter_name", "Color")
    color.set_editor_property("default_value", unreal.LinearColor(1.0, 0.5, 0.5, 1.0))
    edit.connect_material_property(color, "", unreal.MaterialProperty.MP_BASE_COLOR)

    edit.recompile_material(material)
    lib.save_loaded_asset(material)
    log("decal material " + name)
    return material


def ensure():
    sweat_normal = _texture("T_SweatNormal", True)
    sweat_mask = _texture("T_SweatMask", False)
    tear_normal = _texture("T_TearNormal", True)
    tear_mask = _texture("T_TearMask", False)
    # Surface shape only. Writing roughness from a decal (any value tried, 0.08 to 0.4) put white marks
    # on the face: flakes on the forehead, a white line down the cheek. The shine comes from the skin
    # material instead (VIPSigns lowers its roughness for sweat).
    _decal("M_SweatDecal", sweat_normal, sweat_mask, roughness=None, normal_strength=1.0)
    _decal("M_TearDecal", tear_normal, tear_mask, roughness=None, normal_strength=1.0)
    _texture("T_EyeRing", False)
    _tint_decal("M_TintDecal", _texture("T_SoftSpot", False))
