"""Persistent catalog of reusable input mappings."""

from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from functools import lru_cache
import os
from pathlib import Path
import sqlite3
import tempfile
import uuid

from lxml import etree


NESTED_TEMPLATE_ERROR = "Templates cannot contain other templates. Convert linked templates to regular mappings before saving."
TEMPLATE_SNAPSHOT_TAG = "template-snapshot"


def iter_live_xml(root, *tags):
    """Walk mapping XML without visiting the saved copies under template links."""
    walk = etree.iterwalk(root, events=("start",))
    for _, node in walk:
        if node.tag == TEMPLATE_SNAPSHOT_TAG:
            walk.skip_subtree()
        elif not tags or node.tag in tags:
            yield node


@dataclass(frozen=True)
class MappingTemplate:
    id: str
    name: str
    description: str
    keywords: str
    input_kind: str
    xml: bytes
    revision: int = 0
    archived: bool = False
    target_application: str = ""

    @classmethod
    def new(cls, input_kind, xml=b"<container_template/>"):
        return cls(str(uuid.uuid4()), "", "", "", input_kind, xml)

    def duplicate(self):
        return replace(self, id=str(uuid.uuid4()), revision=0, archived=False)


def normalized_kind(input_item):
    from gremlin.input_types import InputType

    override = input_item.getInputType() or input_item.getOverrideInputType()
    return "linear" if override == InputType.JoystickAxis else "momentary"


def parse_xml(source, *, from_file=False):
    parser = etree.XMLParser(remove_comments=True, remove_blank_text=True, resolve_entities=False, no_network=True)
    root = etree.parse(source, parser).getroot() if from_file else etree.fromstring(source, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("Template XML cannot contain a document type declaration.")
    return root


def _validate_mapping_tree(root):
    if root.tag != "container_template":
        raise ValueError("The file is not a mapping template (expected container_template).")
    for node in root.iterdescendants("container", "container_template", "mapping_template_catalog"):
        if node.tag != "container" or node.get("type") == "template-reference":
            raise ValueError(NESTED_TEMPLATE_ERROR)
    if any(child.tag != "container" or not child.get("type") for child in root):
        raise ValueError("Expected a mapping template containing regular containers.")
    return root


def mapping_tree(xml, *, from_file=False):
    return _validate_mapping_tree(parse_xml(xml, from_file=from_file))


def build_mapping_tree(containers):
    root = etree.Element("container_template")
    for container in containers:
        if getattr(container, "catalog_only", False):
            raise ValueError(NESTED_TEMPLATE_ERROR)
        node = container.to_xml()
        if node is None or node.tag != "container":
            raise ValueError("Only regular containers can be saved inside a template.")
        root.append(node)
    return _validate_mapping_tree(root)


def mapping_xml(containers):
    return etree.tostring(build_mapping_tree(containers))


class TemplateCatalog:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS mapping_templates (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    input_kind TEXT NOT NULL CHECK (input_kind IN ('linear', 'momentary')),
                    xml BLOB NOT NULL,
                    revision INTEGER NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0,
                    target_application TEXT NOT NULL DEFAULT ''
                )
            """)
            columns = {column[1] for column in connection.execute("PRAGMA table_info(mapping_templates)")}
            if "target_application" not in columns:
                connection.execute("ALTER TABLE mapping_templates ADD COLUMN target_application TEXT NOT NULL DEFAULT ''")

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            yield connection

    def get(self, template_id):
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM mapping_templates WHERE id = ?", (template_id,)).fetchone()
        return MappingTemplate(*row) if row else None

    def entries(self, input_kind=None, *, include_removed=False):
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM mapping_templates WHERE (archived = 0 OR ?) AND (? IS NULL OR input_kind = ?)",
                (include_removed, input_kind, input_kind),
            ).fetchall()
        return sorted((MappingTemplate(*row) for row in rows), key=lambda entry: (entry.name.casefold(), entry.id))

    def target_applications(self):
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT DISTINCT target_application FROM mapping_templates
                WHERE archived = 0 AND target_application != ''
                ORDER BY target_application COLLATE NOCASE, target_application
            """)
            applications = {}
            for (name,) in rows:
                applications.setdefault(name.casefold(), name)
        return list(applications.values())

    def save(self, entry):
        return self.save_many([entry])[0]

    def save_many(self, entries):
        """Commit the entire selection from an import together."""
        with self._connect() as connection:
            return [self._save(connection, entry) for entry in entries]

    @staticmethod
    def _save(connection, entry):
        entry = replace(entry, id=str(uuid.UUID(entry.id)), name=entry.name.strip(),
                        description=entry.description.strip(), keywords=entry.keywords.strip(),
                        target_application=entry.target_application.strip(),
                        xml=etree.tostring(mapping_tree(entry.xml)))
        if not entry.name:
            raise ValueError("Enter a template name.")
        if entry.input_kind not in ("linear", "momentary"):
            raise ValueError("Select a template input type.")
        fields = (entry.name, entry.description, entry.keywords, entry.input_kind, entry.xml, entry.target_application)
        if entry.revision:
            result = connection.execute("""
                UPDATE mapping_templates
                SET name = ?, description = ?, keywords = ?, input_kind = ?, xml = ?, target_application = ?,
                    revision = revision + 1, archived = 0
                WHERE id = ? AND revision = ? AND input_kind = ?
            """, (*fields, entry.id, entry.revision, entry.input_kind))
            if result.rowcount != 1:
                raise ValueError("The catalog entry has changed. Reopen it before saving.")
        else:
            connection.execute("""
                INSERT INTO mapping_templates
                    (id, name, description, keywords, input_kind, xml, target_application, revision, archived)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0)
            """, (entry.id, *fields))
        return replace(entry, revision=entry.revision + 1, archived=False)

    def delete(self, entry):
        # A profile can refer to this UUID even when its file is currently closed.
        with self._connect() as connection:
            result = connection.execute("""
                UPDATE mapping_templates SET archived = 1, revision = revision + 1
                WHERE id = ? AND revision = ? AND archived = 0
            """, (entry.id, entry.revision))
            if result.rowcount != 1:
                raise ValueError("The catalog entry has changed. Refresh the catalog before deleting it.")

    def delete_permanently(self, entry):
        with self._connect() as connection:
            result = connection.execute(
                "DELETE FROM mapping_templates WHERE id = ? AND revision = ? AND archived = 1",
                (entry.id, entry.revision),
            )
            if result.rowcount != 1:
                raise ValueError("The removed template has changed. Refresh the catalog before deleting it permanently.")


@lru_cache(maxsize=4)
def catalog_at(path):
    return TemplateCatalog(path)


def user_catalog():
    from gremlin.util import userprofile_path

    return catalog_at(Path(userprofile_path()) / "mapping_templates.sqlite3")


def read_export(path, legacy_kind="momentary"):
    path = Path(path)
    root = parse_xml(path.read_bytes())
    if root.tag == "container_template":
        tree = mapping_tree(etree.tostring(root))
        kind = tree.get("input-kind", legacy_kind)
        if kind not in ("momentary", "linear"):
            raise ValueError("The legacy template has an invalid input type.")
        return [replace(MappingTemplate.new(kind, etree.tostring(tree)), name=path.stem)]
    if root.tag != "mapping_template_catalog" or root.get("version") != "1":
        raise ValueError("Choose a GremlinEx template XML file.")
    entries = []
    ids = set()
    for node in root:
        if node.tag != "template" or len(node.findall("container_template")) != 1:
            raise ValueError("The export contains an invalid template entry.")
        template_id = str(uuid.UUID(node.get("id", "")))
        name = node.get("name", "").strip()
        kind = node.get("input-kind")
        if template_id in ids or not name or kind not in ("linear", "momentary"):
            raise ValueError("The export contains duplicate IDs or missing template metadata.")
        ids.add(template_id)
        payload = mapping_tree(etree.tostring(node.find("container_template")))
        entries.append(MappingTemplate(template_id, name, node.findtext("description", ""),
                                       node.findtext("keywords", ""), kind, etree.tostring(payload),
                                       target_application=node.findtext("target-application", "")))
    if not entries:
        raise ValueError("The export does not contain any templates.")
    return entries


def write_xml(path, root):
    path = Path(path).absolute()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".gex-template-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            etree.ElementTree(root).write(stream, pretty_print=True, xml_declaration=True, encoding="UTF-8")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_export(path, entries):
    root = etree.Element("mapping_template_catalog", version="1")
    for entry in entries:
        node = etree.SubElement(root, "template", id=entry.id, name=entry.name, attrib={"input-kind": entry.input_kind})
        etree.SubElement(node, "description").text = entry.description
        etree.SubElement(node, "keywords").text = entry.keywords
        etree.SubElement(node, "target-application").text = entry.target_application
        node.append(mapping_tree(entry.xml))
    write_xml(path, root)
