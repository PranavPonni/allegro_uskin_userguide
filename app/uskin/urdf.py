"""Hand model for the 3-D view: the bundled URDF turned into plain JSON.

The browser draws the same links / joints / STL meshes RViz uses, taken from
ros_ws/src/allegro_hand_packages/allegro_hand_description.
"""
import os
import re
import xml.etree.ElementTree as ET

_MESH_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.(STL|stl)$")


def _floats(text, n, default):
    try:
        vals = [float(x) for x in str(text).split()]
    except ValueError:
        return list(default)
    return vals if len(vals) == n else list(default)


def _origin(el):
    o = el.find("origin") if el is not None else None
    if o is None:
        return [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    return _floats(o.get("xyz", "0 0 0"), 3, (0, 0, 0)), _floats(o.get("rpy", "0 0 0"), 3, (0, 0, 0))


def load(description_dir, side="left"):
    """Parse allegro_hand_description_<side>.urdf -> dict (JSON serialisable)."""
    path = os.path.join(description_dir, "allegro_hand_description_%s.urdf" % side)
    root = ET.parse(path).getroot()
    materials = {}
    for m in root.findall("material"):
        c = m.find("color")
        if c is not None:
            materials[m.get("name")] = _floats(c.get("rgba", "0.5 0.5 0.5 1"), 4, (0.5, 0.5, 0.5, 1))
    links = {}
    for link in root.findall("link"):
        visuals = []
        for v in link.findall("visual"):
            xyz, rpy = _origin(v)
            geo = v.find("geometry")
            mesh = geo.find("mesh") if geo is not None else None
            box = geo.find("box") if geo is not None else None
            color = None
            mat = v.find("material")
            if mat is not None:
                c = mat.find("color")
                if c is not None:
                    color = _floats(c.get("rgba", "0.5 0.5 0.5 1"), 4, (0.5, 0.5, 0.5, 1))
                    materials.setdefault(mat.get("name"), color)
                else:
                    color = materials.get(mat.get("name"))
            item = {"xyz": xyz, "rpy": rpy, "color": color, "material": mat.get("name") if mat is not None else None}
            if mesh is not None:
                fn = os.path.basename(str(mesh.get("filename", "")))
                if not _MESH_NAME_RE.match(fn):
                    continue
                item["mesh"] = fn
                item["scale"] = _floats(mesh.get("scale", "1 1 1"), 3, (1, 1, 1))
            elif box is not None:
                item["box"] = _floats(box.get("size", "0 0 0"), 3, (0, 0, 0))
            else:
                continue
            visuals.append(item)
        links[link.get("name")] = {"visuals": visuals}
    joints = []
    children = set()
    for j in root.findall("joint"):
        xyz, rpy = _origin(j)
        axis = j.find("axis")
        limit = j.find("limit")
        parent = j.find("parent").get("link")
        child = j.find("child").get("link")
        children.add(child)
        joints.append({
            "name": j.get("name"), "type": j.get("type"), "parent": parent, "child": child, "xyz": xyz, "rpy": rpy,
            "axis": _floats(axis.get("xyz", "0 0 1"), 3, (0, 0, 1)) if axis is not None else [0.0, 0.0, 1.0],
            "lower": float(limit.get("lower")) if limit is not None and limit.get("lower") is not None else None,
            "upper": float(limit.get("upper")) if limit is not None and limit.get("upper") is not None else None,
        })
    roots = [n for n in links if n not in children]
    return {"side": side, "file": os.path.basename(path), "root": roots[0] if roots else None, "links": links,
            "joints": joints, "meshes": sorted({v["mesh"] for l in links.values() for v in l["visuals"] if "mesh" in v})}


def mesh_path(description_dir, name):
    """Absolute path of one mesh file, or None if the name is not a plain mesh file name."""
    if not _MESH_NAME_RE.match(name or ""):
        return None
    p = os.path.join(description_dir, "meshes", name)
    return p if os.path.isfile(p) else None
