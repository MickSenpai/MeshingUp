"""Structured command interface for people and AI agents operating MeshingUp."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .project import (
    ProjectError,
    ProjectLibrary,
    accept_layer_mask_proposal,
    add_joint,
    connect_joints,
    create_layer,
    create_project,
    export_composite,
    extract_layer,
    inpaint_layer_holes,
    import_layer_mask,
    import_sprite_layer,
    load_project,
    move_joint,
    propose_layer_masks,
    update_workflow,
    validate_project,
    create_animation_clip,
    create_expression,
    set_expression_value,
    set_joint_parent,
    set_rotation_key,
    set_layer_visibility_key,
)
from .export import export_bundle
from .rig import generate_layer_mesh, render_project_pose, sample_clip, sample_layer_visibility, set_vertex_weight, solve_two_bone_ik
from .decomposition import decompose_project_with_see_through
from .behavior import BehaviorRuntime, BEHAVIOR_STATES, motion_event_from_agent
from .avatar3d import ANIMATION_PRESETS, analyze_avatar_parts, create_avatar_project, animate_avatar3d, enhance_avatar3d, split_materials_avatar3d, attach_avatar, auto_prepare_avatar, autorig_glb, repair_avatar_mesh, validate_project_avatar, validate_glb, validate_vrm


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="meshingupctl", description="Operaciones estructuradas para MeshingUp y agentes de IA.")
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list", help="Lista proyectos registrados y valida si existen.")
    listing.add_argument("--json", action="store_true")

    create = sub.add_parser("create", help="Crea un proyecto portable desde una imagen.")
    create.add_argument("image")
    create.add_argument("output")
    create.add_argument("--name")

    inspect = sub.add_parser("inspect", help="Muestra el manifiesto del proyecto.")
    inspect.add_argument("project")

    validate = sub.add_parser("validate", help="Comprueba el archivo, la imagen y la estructura del esqueleto.")
    validate.add_argument("project")

    joint = sub.add_parser("joint", help="Gestiona pivotes.")
    joint_sub = joint.add_subparsers(dest="joint_action", required=True)
    add = joint_sub.add_parser("add")
    add.add_argument("project")
    add.add_argument("name")
    add.add_argument("x", type=float)
    add.add_argument("y", type=float)
    move = joint_sub.add_parser("move")
    move.add_argument("project")
    move.add_argument("joint_id")
    move.add_argument("x", type=float)
    move.add_argument("y", type=float)
    parent = joint_sub.add_parser("parent", help="Asigna el padre de una articulación; usa 'root' para separar la cadena.")
    parent.add_argument("project")
    parent.add_argument("joint_id")
    parent.add_argument("parent_id")

    layer = sub.add_parser("layer", help="Crea capas de máscara o importa máscaras generadas por IA.")
    layer_sub = layer.add_subparsers(dest="layer_action", required=True)
    layer_add = layer_sub.add_parser("add", help="Crea una máscara vacía del tamaño de la fuente.")
    layer_add.add_argument("project")
    layer_add.add_argument("name")
    layer_import = layer_sub.add_parser("import-mask", help="Añade una máscara PNG existente como capa.")
    layer_import.add_argument("project")
    layer_import.add_argument("name")
    layer_import.add_argument("mask")
    layer_sprite = layer_sub.add_parser("import-sprite", help="Importa una pieza RGBA de tamaño completo como capa editable.")
    layer_sprite.add_argument("project")
    layer_sprite.add_argument("name")
    layer_sprite.add_argument("sprite")
    layer_sprite.add_argument("--hidden", action="store_true", help="Importa la pieza oculta por defecto.")
    layer_extract = layer_sub.add_parser("extract", help="Extrae la pieza RGBA de una capa usando su máscara.")
    layer_extract.add_argument("project")
    layer_extract.add_argument("layer_id")
    layer_inpaint = layer_sub.add_parser("inpaint", help="Rellena la fuente bajo las máscaras usando OpenCV.")
    layer_inpaint.add_argument("project")
    layer_inpaint.add_argument("--radius", type=float, default=3.0)
    layer_inpaint.add_argument("--method", choices=("telea", "ns"), default="telea")
    layer_render = layer_sub.add_parser("render", help="Exporta una composición de base reconstruida y piezas.")
    layer_render.add_argument("project")
    layer_render.add_argument("output")
    layer_propose = layer_sub.add_parser("propose", help="Solicita propuestas SAM 2 con clics y/o una caja.")
    layer_propose.add_argument("project")
    layer_propose.add_argument("layer_id")
    layer_propose.add_argument("--positive", nargs=2, type=float, action="append", default=[])
    layer_propose.add_argument("--negative", nargs=2, type=float, action="append", default=[])
    layer_propose.add_argument("--box", nargs=4, type=float)
    layer_propose.add_argument("--model", default="facebook/sam2.1-hiera-tiny")
    layer_accept = layer_sub.add_parser("accept", help="Acepta una propuesta y la usa como máscara editable.")
    layer_accept.add_argument("project")
    layer_accept.add_argument("layer_id")
    layer_accept.add_argument("proposal_id")

    mesh = sub.add_parser("mesh", help="Genera una malla deformable para una pieza extraída.")
    mesh_sub = mesh.add_subparsers(dest="mesh_action", required=True)
    mesh_generate = mesh_sub.add_parser("generate")
    mesh_generate.add_argument("project")
    mesh_generate.add_argument("layer_id")
    mesh_generate.add_argument("--spacing", type=int, default=28)
    mesh_generate.add_argument("--joint", help="Vincula rígidamente toda la pieza a esta articulación.")

    weight = sub.add_parser("weight", help="Edita los pesos normalizados de un vértice de malla.")
    weight_sub = weight.add_subparsers(dest="weight_action", required=True)
    weight_set = weight_sub.add_parser("set")
    weight_set.add_argument("project")
    weight_set.add_argument("layer_id")
    weight_set.add_argument("vertex", type=int)
    weight_set.add_argument("joint_id")
    weight_set.add_argument("value", type=float)

    clip = sub.add_parser("clip", help="Crea clips y claves de rotación para articulaciones.")
    clip_sub = clip.add_subparsers(dest="clip_action", required=True)
    clip_create = clip_sub.add_parser("create")
    clip_create.add_argument("project")
    clip_create.add_argument("name")
    clip_create.add_argument("--duration", type=int, default=60)
    clip_create.add_argument("--fps", type=int, default=30)
    clip_create.add_argument("--no-loop", action="store_true")
    clip_key = clip_sub.add_parser("key")
    clip_key.add_argument("project")
    clip_key.add_argument("clip_id")
    clip_key.add_argument("joint_id")
    clip_key.add_argument("frame", type=int)
    clip_key.add_argument("rotation", type=float)
    clip_key.add_argument("--interpolation", choices=("smooth", "linear", "cubic"), default="cubic")
    clip_visibility = clip_sub.add_parser("visibility-key", help="Guarda una clave discreta para mostrar u ocultar una pieza.")
    clip_visibility.add_argument("project")
    clip_visibility.add_argument("clip_id")
    clip_visibility.add_argument("layer_id")
    clip_visibility.add_argument("frame", type=int)
    clip_visibility.add_argument("visibility", choices=("visible", "hidden"))

    expression = sub.add_parser("expression", help="Crea expresiones de articulaciones y opacidad por capa.")
    expression_sub = expression.add_subparsers(dest="expression_action", required=True)
    expression_create = expression_sub.add_parser("create")
    expression_create.add_argument("project")
    expression_create.add_argument("name")
    expression_set = expression_sub.add_parser("set")
    expression_set.add_argument("project")
    expression_set.add_argument("expression_id")
    expression_set.add_argument("target_id")
    expression_set.add_argument("value", type=float)
    expression_set.add_argument("--type", choices=("layer_opacity", "joint_rotation"), default="layer_opacity")

    ik = sub.add_parser("ik", help="Resuelve una cadena plana de dos huesos hacia un objetivo.")
    ik_sub = ik.add_subparsers(dest="ik_action", required=True)
    ik_solve = ik_sub.add_parser("solve")
    ik_solve.add_argument("project")
    ik_solve.add_argument("root_id")
    ik_solve.add_argument("middle_id")
    ik_solve.add_argument("tip_id")
    ik_solve.add_argument("x", type=float)
    ik_solve.add_argument("y", type=float)
    ik_solve.add_argument("--bend-direction", choices=("positive", "negative"), default="positive")

    pose = sub.add_parser("pose", help="Renderiza una pose, un fotograma o una expresión.")
    pose_sub = pose.add_subparsers(dest="pose_action", required=True)
    pose_render = pose_sub.add_parser("render")
    pose_render.add_argument("project")
    pose_render.add_argument("output")
    pose_render.add_argument("--clip")
    pose_render.add_argument("--frame", type=float, default=0)
    pose_render.add_argument("--expression")
    pose_render.add_argument("--rotation", nargs=2, action="append", default=[], metavar=("JOINT_ID", "DEGREES"))

    avatar = sub.add_parser("avatar3d", help="Importa y prepara avatares 3D GLB/VRM.")
    avatar_sub = avatar.add_subparsers(dest="avatar_action", required=True)
    avatar_attach = avatar_sub.add_parser("attach", help="Valida y copia un GLB/VRM dentro del proyecto.")
    avatar_attach.add_argument("project")
    avatar_attach.add_argument("model")
    avatar_autorig = avatar_sub.add_parser("autorig", help="Analiza un GLB sin rig y genera esqueleto/pesos usando Blender.")
    avatar_autorig.add_argument("project")
    avatar_autorig.add_argument("--blender", help="Ruta al ejecutable Blender; si se omite, lo busca en PATH.")
    avatar_autorig.add_argument("--forward-axis", choices=("-Y", "+Y", "-X", "+X"), default="-Y")
    avatar_repair = avatar_sub.add_parser("repair", help="Suelda costuras duplicadas y quita geometría muerta del GLB con Blender; conserva el original.")
    avatar_repair.add_argument("project")
    avatar_repair.add_argument("--min-island-vertices", type=int, default=0, help="Elimina islas con menos vértices que este valor. 0 (por defecto) sólo las informa.")
    avatar_repair.add_argument("--blender", help="Ruta al ejecutable Blender; si se omite, detecta PATH o Flatpak.")
    avatar_auto = avatar_sub.add_parser("auto", help="Repara la malla, crea huesos y pesos y añade animaciones base; termina en needs_review.")
    avatar_auto.add_argument("project")
    avatar_auto.add_argument("--forward-axis", choices=("-Y", "+Y", "-X", "+X"), default="-Y")
    avatar_auto.add_argument("--clips", default=",".join(ANIMATION_PRESETS), help="Animaciones base separadas por comas (" + ", ".join(ANIMATION_PRESETS) + ") o 'none'.")
    avatar_auto.add_argument("--skip-repair", action="store_true", help="Riggea el GLB tal como está, sin repararlo.")
    avatar_auto.add_argument("--min-island-vertices", type=int, default=0)
    avatar_auto.add_argument("--blender", help="Ruta al ejecutable Blender; si se omite, detecta PATH o Flatpak.")
    generate = avatar_sub.add_parser("generate", help="Genera un GLB desde la imagen del proyecto con TRELLIS remoto.")
    generate.add_argument("project")
    generate.add_argument("--allow-upload", action="store_true")
    generate.add_argument("--prepare", action="store_true", help="Encadena reparación, rig y clips con Blender.")
    generate.add_argument("--seed", type=int, default=0)
    avatar_sub.add_parser("agent-contract", help="Contrato JSON de evaluación y edición para agentes.")
    for operation in ("evaluate", "evidence", "edit", "review"):
        agent = avatar_sub.add_parser(operation, help="Operación estructurada para agentes 3D: " + operation)
        agent.add_argument("project")
        if operation in {"edit", "review"}:
            agent.add_argument("--request", required=True, help="Archivo JSON conforme a agent-contract.")
        elif operation == "evidence":
            agent.add_argument("--request", help="Archivo JSON opcional con `shots` (poses, morphs o fotogramas de clips); ver agent-contract.")
    avatar_create = avatar_sub.add_parser("create", help="Crea un proyecto 3D-only (sin imagen 2D) desde un GLB/VRM.")
    avatar_create.add_argument("model")
    avatar_create.add_argument("project", help="Ruta del nuevo archivo .meshingup; no sobrescribe uno existente.")
    avatar_create.add_argument("--name")
    avatar_enhance = avatar_sub.add_parser("enhance", help="Añade morphs faciales (parpadeo, boca), dedos separados y huesos secundarios (pelo) al GLB riggeado con Blender; quedan registrados como reconstrucción.")
    avatar_enhance.add_argument("project")
    avatar_enhance.add_argument("--spec", required=True, help="Archivo JSON con `face`, `hands` y/o `secondary_bones` en coordenadas Blender del modelo.")
    avatar_enhance.add_argument("--blender", help="Ruta al ejecutable Blender; si se omite, detecta PATH o Flatpak.")
    avatar_split = avatar_sub.add_parser("split-materials", help="Separa la malla principal en materiales por región (piel, pelo, traje, guantes, botas) como preparación para cambiar ropa; heurística de confianza baja que queda registrada como reconstrucción.")
    avatar_split.add_argument("project")
    avatar_split.add_argument("--blender", help="Ruta al ejecutable Blender; si se omite, detecta PATH o Flatpak.")
    avatar_parts = avatar_sub.add_parser("analyze-parts", help="Detecta islas extraíbles y propone regiones corporales en un GLB usando Blender.")
    avatar_parts.add_argument("project")
    avatar_parts.add_argument("--blender", help="Ruta al ejecutable Blender; si se omite, lo busca en PATH.")
    avatar_parts.add_argument("--forward-axis", choices=("-Y", "+Y", "-X", "+X"), default="-Y")
    avatar_animate = avatar_sub.add_parser("animate", help="Genera un clip GLB desde claves estructuradas (rotaciones en ejes semánticos del rig y pesos de morphs) usando Blender.")
    avatar_animate.add_argument("project")
    avatar_animate.add_argument("name")
    avatar_animate.add_argument("--duration", type=int, required=True, help="Duración del clip en fotogramas.")
    avatar_animate.add_argument("--fps", type=int, default=30)
    avatar_animate.add_argument("--keyframe", nargs=5, action="append", default=[], metavar=("FRAME", "BONE", "RX", "RY", "RZ"), help="Clave de rotación semántica XYZ del rig en grados; se puede repetir.")
    avatar_animate.add_argument("--keyframes-file", help="Archivo JSON con una lista de claves {frame, bone, rotation: [x, y, z]} o {frame, morph, value} (morphs faciales, 0-1); se suma a --keyframe.")
    avatar_animate.add_argument("--blender", help="Ruta al ejecutable Blender; si se omite, detecta PATH o Flatpak.")
    avatar_inspect = avatar_sub.add_parser("inspect", help="Muestra metadatos y capacidades del avatar registrado.")
    avatar_inspect.add_argument("project")
    avatar_validate = avatar_sub.add_parser("validate", help="Comprueba el avatar 3D y sus recursos.")
    avatar_validate.add_argument("project")
    avatar_file_validate = avatar_sub.add_parser("validate-file", help="Valida un archivo GLB/VRM antes de importarlo.")
    avatar_file_validate.add_argument("model")

    behavior = sub.add_parser("behavior", help="Previsualiza comportamientos reactivos con eventos estructurados.")
    behavior_sub = behavior.add_subparsers(dest="behavior_action", required=True)
    behavior_render = behavior_sub.add_parser("render", help="Renderiza una pose reactiva a un instante dado.")
    behavior_render.add_argument("project")
    behavior_render.add_argument("output")
    behavior_render.add_argument("--state", choices=BEHAVIOR_STATES, default="idle")
    behavior_render.add_argument("--seconds", type=float, default=2.0)
    behavior_render.add_argument("--fps", type=int, default=30)
    behavior_render.add_argument("--intensity", type=float, default=0.35)
    behavior_render.add_argument("--event", action="append", default=[], help="Evento JSON externo; puede repetirse.")

    export = sub.add_parser("export", help="Empaqueta el proyecto y sus recursos como un bundle portable.")
    export.add_argument("project")
    export.add_argument("output")

    decompose = sub.add_parser("decompose", help="Separa una ilustración anime en capas con See-through en la nube.")
    decompose.add_argument("project")
    decompose.add_argument("--seed", type=int, default=42)
    decompose.add_argument("--allow-upload", action="store_true", help="Confirma que la imagen puede enviarse a Hugging Face.")

    bone = sub.add_parser("bone", help="Conecta dos pivotes existentes.")
    bone_sub = bone.add_subparsers(dest="bone_action", required=True)
    connect = bone_sub.add_parser("connect")
    connect.add_argument("project")
    connect.add_argument("start_id")
    connect.add_argument("end_id")

    status = sub.add_parser("status", help="Actualiza etapa y estado del trabajo autónomo.")
    status.add_argument("project")
    status.add_argument("state", choices=("queued", "in_progress", "needs_review", "ready", "failed"))
    status.add_argument("stage")
    status.add_argument("--detail", default="")
    status.add_argument("--progress", type=int)
    status.add_argument("--task-id")
    return parser


def _emit(value: object, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(value, ensure_ascii=False, indent=2))
    elif isinstance(value, str):
        print(value)
    else:
        print(json.dumps(value, ensure_ascii=False, indent=2))


def main() -> None:
    args = _parser().parse_args()
    try:
        if args.command == "list":
            _emit(ProjectLibrary().list_projects(), args.json)
        elif args.command == "create":
            path = create_project(args.image, args.output, args.name)
            warnings = []
            try:
                ProjectLibrary().add(path)
            except OSError:
                warnings.append("El proyecto se creó, pero no se pudo registrar en la biblioteca. Ábrelo desde su archivo.")
            _emit({"created": str(path), "project": load_project(path), "warnings": warnings})
        elif args.command == "inspect":
            project = load_project(args.project)
            _emit({key: value for key, value in project.items() if not key.startswith("_")})
        elif args.command == "validate":
            result = validate_project(args.project)
            _emit(result)
            if result["errors"]:
                raise SystemExit(2)
            if result["warnings"]:
                raise SystemExit(1)
        elif args.command == "joint" and args.joint_action == "add":
            joint_id = add_joint(args.project, args.name, args.x, args.y)
            _emit({"joint_id": joint_id})
        elif args.command == "joint" and args.joint_action == "move":
            move_joint(args.project, args.joint_id, args.x, args.y)
            _emit({"moved": args.joint_id})
        elif args.command == "joint" and args.joint_action == "parent":
            set_joint_parent(args.project, args.joint_id, None if args.parent_id == "root" else args.parent_id)
            _emit({"joint_id": args.joint_id, "parent_id": None if args.parent_id == "root" else args.parent_id})
        elif args.command == "layer" and args.layer_action == "add":
            layer_id = create_layer(args.project, args.name)
            _emit({"layer_id": layer_id})
        elif args.command == "layer" and args.layer_action == "import-mask":
            layer_id = import_layer_mask(args.project, args.name, args.mask)
            _emit({"layer_id": layer_id})
        elif args.command == "layer" and args.layer_action == "import-sprite":
            layer_id = import_sprite_layer(args.project, args.name, args.sprite, visible=not args.hidden)
            _emit({"layer_id": layer_id})
        elif args.command == "layer" and args.layer_action == "extract":
            sprite = extract_layer(args.project, args.layer_id)
            _emit({"sprite": str(sprite)})
        elif args.command == "layer" and args.layer_action == "inpaint":
            image = inpaint_layer_holes(args.project, args.radius, args.method)
            _emit({"base_image": str(image), "review_required": True})
        elif args.command == "layer" and args.layer_action == "render":
            output = export_composite(args.project, args.output)
            _emit({"composite": str(output)})
        elif args.command == "layer" and args.layer_action == "propose":
            proposals = propose_layer_masks(
                args.project,
                args.layer_id,
                [tuple(point) for point in args.positive],
                [tuple(point) for point in args.negative],
                tuple(args.box) if args.box else None,
                args.model,
            )
            _emit({"proposals": proposals})
        elif args.command == "layer" and args.layer_action == "accept":
            mask = accept_layer_mask_proposal(args.project, args.layer_id, args.proposal_id)
            _emit({"accepted_mask": str(mask)})
        elif args.command == "mesh" and args.mesh_action == "generate":
            mesh = generate_layer_mesh(args.project, args.layer_id, args.spacing, bind_joint_id=args.joint)
            _emit({"layer_id": args.layer_id, "vertex_count": len(mesh["points"]), "triangle_count": len(mesh["triangles"])})
        elif args.command == "weight" and args.weight_action == "set":
            set_vertex_weight(args.project, args.layer_id, args.vertex, args.joint_id, args.value)
            _emit({"layer_id": args.layer_id, "vertex": args.vertex, "joint_id": args.joint_id, "weight": args.value})
        elif args.command == "clip" and args.clip_action == "create":
            clip_id = create_animation_clip(args.project, args.name, args.duration, args.fps, not args.no_loop)
            _emit({"clip_id": clip_id})
        elif args.command == "clip" and args.clip_action == "key":
            set_rotation_key(args.project, args.clip_id, args.joint_id, args.frame, args.rotation, args.interpolation)
            _emit({"clip_id": args.clip_id, "joint_id": args.joint_id, "frame": args.frame})
        elif args.command == "clip" and args.clip_action == "visibility-key":
            set_layer_visibility_key(args.project, args.clip_id, args.layer_id, args.frame, args.visibility == "visible")
            _emit({"clip_id": args.clip_id, "layer_id": args.layer_id, "frame": args.frame, "visible": args.visibility == "visible"})
        elif args.command == "expression" and args.expression_action == "create":
            expression_id = create_expression(args.project, args.name)
            _emit({"expression_id": expression_id})
        elif args.command == "expression" and args.expression_action == "set":
            set_expression_value(args.project, args.expression_id, args.target_id, args.value, args.type)
            _emit({"expression_id": args.expression_id, "target_id": args.target_id, "value": args.value})
        elif args.command == "ik" and args.ik_action == "solve":
            direction = 1 if args.bend_direction == "positive" else -1
            result = solve_two_bone_ik(load_project(args.project)["joints"], args.root_id, args.middle_id, args.tip_id, args.x, args.y, direction)
            _emit({"rotations": result, "target": [args.x, args.y]})
        elif args.command == "pose" and args.pose_action == "render":
            rotations = {joint_id: float(value) for joint_id, value in args.rotation}
            if args.clip:
                project_data = load_project(args.project)
                clip_data = next((item for item in project_data.get("animations", []) if item.get("id") == args.clip), None)
                if clip_data is None:
                    raise ProjectError(f"No existe el clip {args.clip}.")
                clip_frame = args.frame % clip_data["duration"] if clip_data.get("loop") and clip_data["duration"] else args.frame
                rotations = {**sample_clip(clip_data, clip_frame), **rotations}
                visibility = sample_layer_visibility(clip_data, clip_frame)
            else:
                visibility = {}
            image = render_project_pose(args.project, rotations, expression_id=args.expression, layer_visibility=visibility)
            output = Path(args.output).expanduser().resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            image.save(output)
            _emit({"render": str(output), "frame": args.frame, "clip": args.clip, "expression": args.expression})
        elif args.command == "avatar3d" and args.avatar_action == "agent-contract":
            from .agent3d import contract
            _emit(contract())
        elif args.command == "avatar3d" and args.avatar_action in {"evaluate", "evidence", "edit", "review"}:
            from .agent3d import operate
            payload = None
            if getattr(args, "request", None):
                try:
                    payload = json.loads(Path(args.request).read_text())
                except (OSError, ValueError) as exc:
                    raise ProjectError("No pude leer la solicitud JSON.") from exc
            _emit(operate(args.project, args.avatar_action, payload))
        elif args.command == "avatar3d" and args.avatar_action == "generate":
            from .generation3d import generate_avatar
            _emit(generate_avatar(args.project, allow_upload=args.allow_upload, prepare=args.prepare, seed=args.seed))
        elif args.command == "avatar3d" and args.avatar_action == "attach":
            result = attach_avatar(args.project, args.model, actor="agent")
            _emit(result)
        elif args.command == "avatar3d" and args.avatar_action == "autorig":
            result = autorig_glb(args.project, blender_path=args.blender, forward_axis=args.forward_axis, actor="agent")
            _emit(result)
        elif args.command == "avatar3d" and args.avatar_action == "create":
            _emit(create_avatar_project(args.model, args.project, name=args.name, actor="agent"))
        elif args.command == "avatar3d" and args.avatar_action == "enhance":
            try:
                spec = json.loads(Path(args.spec).expanduser().read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ProjectError("No pude leer la solicitud JSON de mejora.") from exc
            _emit(enhance_avatar3d(args.project, spec, blender_path=args.blender, actor="agent"))
        elif args.command == "avatar3d" and args.avatar_action == "split-materials":
            _emit(split_materials_avatar3d(args.project, blender_path=args.blender, actor="agent"))
        elif args.command == "avatar3d" and args.avatar_action == "repair":
            _emit(repair_avatar_mesh(args.project, blender_path=args.blender, min_island_vertices=args.min_island_vertices, actor="agent"))
        elif args.command == "avatar3d" and args.avatar_action == "auto":
            clips = [] if args.clips.strip().casefold() == "none" else [item.strip() for item in args.clips.split(",") if item.strip()]
            _emit(auto_prepare_avatar(
                args.project, blender_path=args.blender, forward_axis=args.forward_axis, repair=not args.skip_repair,
                min_island_vertices=args.min_island_vertices, clips=clips, actor="agent",
            ))
        elif args.command == "avatar3d" and args.avatar_action == "analyze-parts":
            result = analyze_avatar_parts(args.project, blender_path=args.blender, forward_axis=args.forward_axis, actor="agent")
            _emit(result)
        elif args.command == "avatar3d" and args.avatar_action == "animate":
            try:
                keyframes = [
                    {"frame": int(frame), "bone": bone, "rotation": [float(rx), float(ry), float(rz)]}
                    for frame, bone, rx, ry, rz in args.keyframe
                ]
            except ValueError as exc:
                raise ProjectError("Cada --keyframe requiere frame entero y tres rotaciones numéricas.") from exc
            if args.keyframes_file:
                try:
                    extra = json.loads(Path(args.keyframes_file).expanduser().read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise ProjectError("No pude leer el archivo JSON de claves.") from exc
                if not isinstance(extra, list):
                    raise ProjectError("El archivo de claves debe contener una lista.")
                keyframes.extend(extra)
            result = animate_avatar3d(
                args.project, args.name, args.duration, args.fps, keyframes,
                blender_path=args.blender, actor="agent",
            )
            _emit(result)
        elif args.command == "avatar3d" and args.avatar_action in {"inspect", "validate"}:
            project_data = load_project(args.project)
            result = validate_project_avatar(project_data, args.project)
            if not result:
                raise ProjectError("El proyecto no tiene un avatar3d registrado. Usa `meshingupctl avatar3d attach`.")
            _emit({"avatar": project_data.get("avatar3d"), "validation": result})
            if result["errors"]:
                raise SystemExit(2)
        elif args.command == "avatar3d" and args.avatar_action == "validate-file":
            suffix = Path(args.model).suffix.casefold()
            if suffix not in {".glb", ".vrm"}:
                raise ProjectError("Formato no compatible. Usa un archivo .glb o .vrm.")
            result = validate_vrm(args.model) if suffix == ".vrm" else validate_glb(args.model)
            _emit(result)
            if result["errors"]:
                raise SystemExit(2)
        elif args.command == "behavior" and args.behavior_action == "render":
            if args.fps < 1 or args.seconds < 0:
                raise ProjectError("fps debe ser positivo y seconds no puede ser negativo.")
            project_data = load_project(args.project)
            runtime = BehaviorRuntime(project_data)
            runtime.dispatch({"type": "state", "state": args.state, "intensity": args.intensity})
            events = []
            for encoded in args.event:
                value = json.loads(encoded)
                if not isinstance(value, dict):
                    raise ProjectError("Cada --event debe ser un objeto JSON.")
                event = value.get("event", value)
                if event.get("type") in {"agent.status", "agent.phase", "tts.viseme", "speech.viseme", "speech.level", "agent.gesture", "agent.gaze"}:
                    event = motion_event_from_agent(event)
                events.append((max(0.0, float(value.get("at", 0.0))), event))
            events.sort(key=lambda item: item[0])
            event_index = 0
            frame_count = round(args.seconds * args.fps)
            for frame_index in range(frame_count + 1):
                elapsed = frame_index / args.fps
                while event_index < len(events) and events[event_index][0] <= elapsed:
                    runtime.dispatch(events[event_index][1])
                    event_index += 1
                pose = runtime.update(1.0 / args.fps)
            output = Path(args.output).expanduser().resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            image = render_project_pose(args.project, pose["rotations"], layer_visibility=pose["layer_visibility"], facial_parameters=pose["facial_parameters"], translation=pose.get("translation"))
            image.save(output)
            _emit({"render": str(output), "state": pose["state"], "seconds": args.seconds, "fps": args.fps, "facial_parameters": pose["facial_parameters"]})
        elif args.command == "export":
            output = export_bundle(args.project, args.output)
            _emit({"bundle": str(output)})
        elif args.command == "decompose":
            if not args.allow_upload:
                raise ProjectError("Esta operación envía una copia de la imagen a Hugging Face. Repite con --allow-upload si lo autorizas.")
            result = decompose_project_with_see_through(args.project, seed=args.seed)
            _emit(result)
        elif args.command == "bone" and args.bone_action == "connect":
            connect_joints(args.project, args.start_id, args.end_id)
            _emit({"connected": [args.start_id, args.end_id]})
        elif args.command == "status":
            update_workflow(args.project, args.state, args.stage, args.detail, args.progress, args.task_id)
            _emit({"status": args.state, "stage": args.stage, "progress": args.progress, "task_id": args.task_id, "detail": args.detail})
    except ProjectError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
