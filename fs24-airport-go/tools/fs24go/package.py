"""From the workspace to a project folder that the MSFS 2024 SDK can build: project file, package definition, airport file, placed buildings.

The airport itself is written by airport_xml.py. Nothing is built here: building needs the simulator, see sprint 3 in references/sprints.md.
Not proven in the simulator: that models need "model_turn" 180, so that glTF north (-Z) faces true north. The test box answers that one.
"""
import hashlib
import json
import re
import shutil
import struct
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

from .airport_xml import GUID, airport_file, at
from .core import Frame, Workspace, WorkspaceError, line, number, read_json, write_json

MARKER = 'made-by-go.json'          # names the files of this tool; a folder without it is not touched
SCENERY, MODELS = 'PackageSources/scenery', 'PackageSources/ModelLib'
MODEL_FILES = ('.xml', '.gltf', '.bin', '.png', '.jpg', '.jpeg', '.tif', '.tga', '.dds')
EMPTY = b'<?xml version="1.0" encoding="utf-8"?>\n<FSData version="9.0"></FSData>\n'
BOX = 10.0
# Side, outward direction in glTF axes (x east, y up, z south), color.
SIDES = (('east red', (1, 0, 0), (.8, .05, .05)), ('west green', (-1, 0, 0), (.05, .6, .1)), ('north blue', (0, 0, -1), (.05, .15, .8)),
         ('south yellow', (0, 0, 1), (.9, .75, .05)), ('top white', (0, 1, 0), (.9, .9, .9)))

PROJECT_XML = '''<?xml version="1.0" encoding="utf-8"?>
<Project Version="2" Name="{name}" FolderName="Packages" MetadataFolderName="PackagesMetadata">
  <OutputDirectory>.</OutputDirectory>
  <TemporaryOutputDirectory>_PackageInt</TemporaryOutputDirectory>
  <Packages>
    <Package>PackageDefinitions\\{name}.xml</Package>
  </Packages>
  <PublishingGroups/>
</Project>
'''
PACKAGE_XML = '''<?xml version="1.0" encoding="utf-8"?>
<AssetPackage Version="0.1.0">
  <ItemSettings>
    <ContentType>SCENERY</ContentType>
    <Title>{title}</Title>
    <Manufacturer></Manufacturer>
    <Creator>{creator}</Creator>
  </ItemSettings>
  <Flags>
    <VisibleInStore>false</VisibleInStore>
    <CanBeReferenced>false</CanBeReferenced>
  </Flags>
  <PackageOrderHint>CUSTOM_AIRPORT</PackageOrderHint>
  <AssetGroups>
{groups}  </AssetGroups>
</AssetPackage>
'''
GROUP_XML = '''    <AssetGroup Name="{group}">
      <Type Version="{version}">{kind}</Type>
      <Flags>
        <FSXCompatibility>false</FSXCompatibility>
      </Flags>
      <AssetDir>{folder}\\</AssetDir>
      <OutputDir>Scenery\\{name}\\scenery\\</OutputDir>
    </AssetGroup>
'''


def stable_guid(*words):
    """The same words give the same GUID in every run, so that a second build replaces the objects of the first."""
    return '{' + str(uuid.uuid5(uuid.NAMESPACE_URL, 'fs24-airport-go/' + '/'.join(words))).upper() + '}'


def xml_bytes(root):
    ET.indent(root, ' ')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'


def package_name(ws):
    given = ws.airport.get('package') or {}
    if not isinstance(given, dict):
        raise WorkspaceError('airport.json: "package" must be like {"name": "fs24-xxxx", "creator": "..."}')
    name = str(given.get('name') or f'fs24-{ws.airport["ident"]}'.lower())
    if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)+', name) or len(name) > 60:
        raise WorkspaceError(f'package name "{name}": use small letters and digits in two or more parts, such as fs24-xxxx')
    return name, str(given.get('creator') or '')


# ---------------------------------------------------------------- models and placements

def model_guid(file):
    """GUID of a model definition, or None for other XML files such as those beside textures."""
    try:
        root = ET.parse(file).getroot()
    except ET.ParseError as error:
        raise WorkspaceError(f'{file}: not valid XML ({error})') from None
    if root.tag != 'ModelInfo':
        return None
    found = GUID.fullmatch(root.get('guid') or '')
    if not found:
        raise WorkspaceError(f'{file}: ModelInfo needs a guid')
    for lod in root.iter('LOD'):
        name = lod.get('ModelFile') or ''
        if name and not (file.parent / name).is_file():
            raise WorkspaceError(f'{file}: {name} is missing')
    return '{' + found[1].upper() + '}'


def find_models(ws, notes):
    """({"GROUP/building": GUID}, {path in the project: source file}) from buildings/GROUP/msfs/."""
    guids, files, other = {}, {}, 0
    for folder in sorted(ws.path('buildings').glob('*/msfs')):
        for file in sorted(f for f in folder.rglob('*') if f.is_file()):
            source = ws.inside(file.relative_to(ws.root).as_posix())
            if file.suffix.lower() not in MODEL_FILES:
                other += 1
                continue
            files[f'{MODELS}/{folder.parent.name}/{file.relative_to(folder).as_posix()}'] = source
            guid = model_guid(source) if file.suffix.lower() == '.xml' else None
            if guid:
                if guid in guids.values():
                    raise WorkspaceError(f'{file}: its guid belongs to another model too')
                guids[f'{folder.parent.name}/{file.stem}'] = guid
    if other:
        notes.append(f'{other} files in buildings/*/msfs are not model files and were not copied')
    return guids, files


def scenery_object(name, lat, lon, heading, guid):
    """A model that stands on the simulator's ground, so that no height is needed."""
    item = ET.Element('SceneryObject', displayName=name, instanceId=stable_guid('object', name), **at(lat, lon), alt='0', altitudeIsAgl='TRUE', snapToGround='TRUE',
                      snapToNormal='FALSE', pitch='0', bank='0', heading=f'{heading % 360:.4f}', imageComplexity='VERY_SPARSE')
    ET.SubElement(item, 'LibraryObject', name=guid, scale='1')
    return item


def placed_buildings(ws, turn, guids, notes):
    from .layout import place
    objects, without = [], []
    for file in sorted(ws.path('buildings').glob('*/placements.json')):
        found = read_json(file)
        if not isinstance(found, list) or not all(isinstance(x, dict) and 'file' in x for x in found):
            raise WorkspaceError(f'{file} is not a list of buildings with "file"')
        for i, item in enumerate(found):
            key = f'{file.parent.name}/{Path(str(item["file"])).stem}'
            place(ws.frame, item.get('lat'), item.get('lon'), str(file))
            if key not in guids:
                without.append(key)
                continue
            heading = number(item.get('heading_true'), f'{file}: heading_true', -360, 360, 0.0)
            objects.append(scenery_object(f'{key} {i}', item['lat'], item['lon'], heading + turn, guids[key]))
    if without:
        notes.append(f'{len(without)} buildings NOT in the package, because buildings/GROUP/msfs/ has no model for them: {", ".join(without[:8])}{" ..." if len(without) > 8 else ""}')
    if objects:
        notes.append('stock buildings under yours are not removed, see msfs-model-export-and-packaging')
    return objects


# ---------------------------------------------------------------- the test box

def box_model(name):
    """{file name: bytes} of a 10 m cube on the ground with another color on each side. It shows which way models face and whether they are mirrored."""
    data, views, accessors, meshes, looks = b'', [], [], [], []

    def add(values, form, kind, target):
        nonlocal data
        flat = [x for row in values for x in row]
        views.append(dict(buffer=0, byteOffset=len(data), byteLength=len(flat) * struct.calcsize(form), target=target))
        accessors.append(dict(bufferView=len(views) - 1, componentType=5126 if form == 'f' else 5123, count=len(values), type=kind))
        data += struct.pack(f'<{len(flat)}{form}', *flat)
        data += b'\0' * (-len(data) % 4)
        return len(accessors) - 1
    for i, (side, out, color) in enumerate(SIDES):
        # Two directions in the face, with their cross product pointing out: that makes the corners run counterclockwise, as glTF wants.
        a = (0, 0, -out[0]) if out[0] else (out[2] or 1, 0, 0)
        b = (0, 0, -1) if out[1] else (0, 1, 0)
        corners = [tuple(BOX / 2 * (o + s * x + t * y) + (BOX / 2 if axis == 1 else 0) for axis, (o, x, y) in enumerate(zip(out, a, b)))
                   for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        position = add(corners, 'f', 'VEC3', 34962)
        accessors[position].update(min=[min(c) for c in zip(*corners)], max=[max(c) for c in zip(*corners)])
        attributes = dict(POSITION=position, NORMAL=add([out] * 4, 'f', 'VEC3', 34962), TEXCOORD_0=add(((0, 1), (1, 1), (1, 0), (0, 0)), 'f', 'VEC2', 34962))
        faces = add([(k,) for k in (0, 1, 2, 0, 2, 3)], 'H', 'SCALAR', 34963)
        meshes.append(dict(name=side, primitives=[dict(attributes=attributes, indices=faces, material=i, mode=4)]))
        looks.append(dict(name=side, pbrMetallicRoughness=dict(baseColorFactor=[*color, 1.0], metallicFactor=0.0, roughnessFactor=.9)))
    gltf = dict(asset=dict(version='2.0', generator='fs24-airport-go', extensions=dict(ASOBO_normal_map_convention=dict(tangent_space_convention='DirectX'))),
                extensionsUsed=['ASOBO_normal_map_convention'], scene=0, scenes=[dict(name='Scene', nodes=list(range(len(meshes))))],
                nodes=[dict(name=m['name'], mesh=i) for i, m in enumerate(meshes)], meshes=meshes, materials=looks, accessors=accessors, bufferViews=views,
                buffers=[dict(uri=f'{name}_LOD00.bin', byteLength=len(data))])
    info = (f'<?xml version="1.0" encoding="utf-8"?>\n<ModelInfo version="1.1" guid="{stable_guid("model", name)}">\n  <LODS>\n'
            f'    <LOD ModelFile="{name}_LOD00.gltf" />\n  </LODS>\n</ModelInfo>\n')
    return {f'{name}.xml': info.encode(), f'{name}_LOD00.gltf': (json.dumps(gltf, indent=1) + '\n').encode(), f'{name}_LOD00.bin': data}


def test_box(ws, name, turn):
    """(files, object): beside the middle of the first runway, to the right when looking from end 1 to end 2."""
    row = ws.rows('layout', 'runways.csv')[0]
    lat1, lon1, lat2, lon2 = (float(row[k]) for k in ('lat1', 'lon1', 'lat2', 'lon2'))
    length, _ = line(lat1, lon1, lat2, lon2)
    frame = Frame(lat1, lon1)
    e, n = frame.en(lat2, lon2)
    aside = (float(row['width_m']) / 2 + 30) / length
    model = f'{name}-test-box'
    files = {f'{MODELS}/{model}/{k}': v for k, v in box_model(model).items()}
    return files, scenery_object(model, *frame.latlon(e / 2 + n * aside, n / 2 - e * aside), turn, stable_guid('model', model))


# ---------------------------------------------------------------- writing

def digest(content):
    if isinstance(content, bytes):
        return hashlib.sha256(content).hexdigest()
    with open(content, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def earlier_files(target, force):
    """{path: checksum} of the files that this tool wrote before. Refuses a folder of somebody else, and files that were changed since."""
    if target.exists() and not target.is_dir():
        raise WorkspaceError(f'{target} is a file')
    marker = target / MARKER
    if not marker.is_file():
        if target.is_dir() and any(target.iterdir()):
            raise WorkspaceError(f'{target} has files in it and was not made by this command. Nothing was changed; choose another folder with --out')
        return {}
    found = read_json(marker)
    files = found.get('files') if isinstance(found, dict) else None
    # Files named here may be deleted, so a marker from somebody else must not reach out of the folder.
    if not isinstance(files, dict) or not all((target / name).resolve().is_relative_to(target) for name in files):
        raise WorkspaceError(f'{marker} is damaged. Nothing was changed; choose another folder with --out')
    changed = [name for name, known in files.items() if (target / name).is_file() and digest(target / name) != known]
    if changed and not force:
        raise WorkspaceError(f'changed since this command wrote them: {", ".join(changed[:6])}. Put the change into the workspace, then use --force to write over them')
    return files


def write_project(target, files, earlier):
    for name in sorted(set(earlier) - set(files)):
        # A scenery file that the editor has loaded must not vanish: every later build failed then (observed). An empty one is fine.
        if name.startswith(SCENERY):
            files[name] = EMPTY
        else:
            (target / name).unlink(missing_ok=True)
    # The marker comes first, so that a stopped run is still known as ours.
    sums = {name: digest(content) for name, content in sorted(files.items())}
    write_json(target / MARKER, dict(about='Written by go.py package, which writes over these files. Change the workspace, not them.', files=sums))
    for name, content in files.items():
        file = target / name
        file.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            file.write_bytes(content)
        else:
            shutil.copyfile(content, file)


def project_files(ws, only_runways, box):
    """(files as {path: bytes or source file}, counts, notes, package name)."""
    name, creator = package_name(ws)
    turn = number(ws.airport.get('model_turn'), 'airport.json: model_turn', -360, 360, 180.0)
    airport, count, notes = airport_file(ws, only_runways)
    guids, files, objects = {}, {}, []
    if not only_runways:
        guids, files = find_models(ws, notes)
        objects = placed_buildings(ws, turn, guids, notes)
        count['buildings'] = len(objects)
        if ws.path('lamps', 'plan.json').is_file():
            notes.append('lamps of lamps/plan.json are not written: they belong into the models')
    if box:
        more, item = test_box(ws, name, turn)
        files.update(more)
        objects.append(item)
    groups = GROUP_XML.format(group=name, version=0, kind='BGL', folder='PackageSources\\scenery', name=name)
    if files:
        groups += GROUP_XML.format(group=f'{name}-models', version=1, kind='ModelLib', folder='PackageSources\\ModelLib', name=name)
    if objects:
        root = ET.Element('FSData', version='9.0')
        root.extend(objects)
        files[f'{SCENERY}/objects.xml'] = xml_bytes(root)
    files[f'{SCENERY}/{name}.xml'] = xml_bytes(airport)
    files[f'{name}.xml'] = PROJECT_XML.format(name=name).encode()
    files[f'PackageDefinitions/{name}.xml'] = PACKAGE_XML.format(title=escape(f'{ws.airport["ident"]} {ws.airport["name"]}'), creator=escape(creator), groups=groups).encode()
    files['.gitignore'] = b'Packages/\nPackagesMetadata/\n_PackageInt/\n'
    return files, count, notes, name


def add_package(p):
    p.add_argument('--only', choices=('runways',), help='the smallest package, for the first load in sprint 3')
    p.add_argument('--out', metavar='FOLDER', help='project folder (default: project in the workspace)')
    p.add_argument('--test-box', action='store_true', help='add a 10 m cube beside the first runway, blue side north and red side east')
    p.add_argument('--force', action='store_true', help='write over files of this command that were changed by hand or by an editor')


def run_package(args):
    ws = Workspace(args.ws)
    target = (Path(args.out) if args.out else ws.path('project')).resolve()
    earlier = earlier_files(target, args.force)
    files, count, notes, name = project_files(ws, args.only == 'runways', args.test_box)
    write_project(target, files, earlier)
    print(f'{target}: ' + ', '.join(f'{n} {what}' for what, n in count.items()) + (', test box' if args.test_box else ''))
    for note in notes:
        print('  ' + note)
    print('Not built and not seen in the simulator yet. Heights, headings and surfaces are to be checked in the first load.')
    print(f'next: build {target / (name + ".xml")}, see "3. First light" in references/sprints.md')


COMMANDS = {'package': ('write the MSFS 2024 project folder: airport file, placed models, package definition', add_package, run_package)}
