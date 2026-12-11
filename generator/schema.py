import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
INT_TYPES = {"INT", "INTEGER", "BIGINT", "SMALLINT", "TINYINT", "MEDIUMINT", "SERIAL", "BIGSERIAL", "SMALLSERIAL", "INT2", "INT4", "INT8"}
FLOAT_TYPES = {"FLOAT", "DOUBLE", "DOUBLE PRECISION", "REAL", "DECIMAL", "NUMERIC", "NUMBER", "MONEY", "FLOAT4", "FLOAT8"}
BOOL_TYPES = {"BOOL", "BOOLEAN", "BIT"}
JSON_TYPES = {"JSON", "JSONB"}
SERIAL_TYPES = {"SERIAL", "BIGSERIAL", "SMALLSERIAL"}
PRISMA_TYPES = {
    "Int": "INT",
    "BigInt": "BIGINT",
    "Float": "FLOAT",
    "Decimal": "DECIMAL",
    "Boolean": "BOOLEAN",
    "String": "VARCHAR",
    "DateTime": "TIMESTAMP",
    "Json": "JSON",
    "Bytes": "BYTEA",
}


@dataclass
class Column:
    name: str
    sql_type: str
    nullable: bool = True
    primary: bool = False
    unique: bool = False
    auto: bool = False
    has_default: bool = False

    @property
    def category(self):
        base = self.sql_type.upper()
        if base in INT_TYPES:
            return "int"
        if base in FLOAT_TYPES:
            return "float"
        if base in BOOL_TYPES:
            return "bool"
        if base in JSON_TYPES:
            return "json"
        return "str"

    @property
    def required(self):
        return not self.nullable and not self.has_default and not self.auto


@dataclass
class Table:
    name: str
    columns: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    @property
    def pk(self):
        for column in self.columns:
            if column.primary:
                return column
        for column in self.columns:
            if column.name.lower() == "id":
                return column
        return self.columns[0]

    @property
    def writable(self):
        return [c for c in self.columns if not c.auto]

    @property
    def updatable(self):
        pk = self.pk.name
        return [c for c in self.writable if c.name != pk]

    @property
    def names(self):
        return [c.name for c in self.columns]

    @property
    def writable_names(self):
        return [c.name for c in self.writable]

    @property
    def updatable_names(self):
        return [c.name for c in self.updatable]

    @property
    def required_names(self):
        return [c.name for c in self.writable if c.required]

    @property
    def update_required_names(self):
        return [c.name for c in self.updatable if c.required]

    @property
    def slug(self):
        return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", self.name).lower()

    @property
    def class_name(self):
        return "".join(part[:1].upper() + part[1:] for part in self.slug.split("_") if part)


def _sql_type(kind):
    if kind is None:
        return "TEXT"
    base = kind.sql().split("(")[0].upper().strip()
    return re.sub(r"\s+(UNSIGNED|SIGNED)$", "", base)


def _column(node):
    column = Column(name=node.name, sql_type=_sql_type(node.args.get("kind")))
    for constraint in node.args.get("constraints") or []:
        spec = constraint.args.get("kind")
        if isinstance(spec, exp.PrimaryKeyColumnConstraint):
            column.primary = True
        elif isinstance(spec, exp.NotNullColumnConstraint):
            column.nullable = bool(spec.args.get("allow_null"))
        elif isinstance(spec, exp.UniqueColumnConstraint):
            column.unique = True
        elif isinstance(spec, (exp.AutoIncrementColumnConstraint, exp.GeneratedAsIdentityColumnConstraint)):
            column.auto = True
        elif isinstance(spec, exp.DefaultColumnConstraint):
            column.has_default = True
    if column.sql_type in SERIAL_TYPES:
        column.auto = True
    if column.primary:
        column.nullable = False
    return column


def _table_from_create(statement):
    schema = statement.this
    if str(statement.args.get("kind", "")).upper() != "TABLE":
        return None
    if not isinstance(schema, exp.Schema) or not isinstance(schema.this, exp.Table):
        return None
    columns = []
    primary_names = set()
    for item in schema.expressions:
        if isinstance(item, exp.ColumnDef):
            columns.append(_column(item))
            continue
        node = item if isinstance(item, exp.PrimaryKey) else item.find(exp.PrimaryKey)
        if node is not None:
            primary_names.update(i.name for i in node.find_all(exp.Identifier))
    columns = [c for c in columns if IDENTIFIER.match(c.name)]
    for column in columns:
        if column.name in primary_names:
            column.primary = True
            column.nullable = False
    name = schema.this.name
    if not columns or not IDENTIFIER.match(name):
        return None
    return Table(name, columns)


def parse_sql(content):
    for dialect in ("postgres", "mysql", "sqlite", "tsql", "oracle", None):
        try:
            statements = sqlglot.parse(content, read=dialect)
        except Exception:
            continue
        tables = {}
        for statement in statements:
            if isinstance(statement, exp.Create):
                table = _table_from_create(statement)
                if table:
                    tables[table.name.lower()] = table
        if tables:
            return tables
    return {}


def parse_prisma(content):
    enums = set(re.findall(r"^\s*enum\s+(\w+)", content, flags=re.MULTILINE))
    tables = {}
    for match in re.finditer(r"^\s*model\s+(\w+)\s*\{(.*?)^\s*\}", content, flags=re.MULTILINE | re.DOTALL):
        name, body = match.groups()
        columns = []
        table_name = name
        for line in body.splitlines():
            parts = line.split("//")[0].split()
            table_map = re.search(r'@@map\(\s*["\']([^"\']+)["\']\s*\)', line)
            if table_map:
                table_name = table_map.group(1)
                continue
            if len(parts) < 2 or parts[0].startswith("@@"):
                continue
            field_name, field_type = parts[0], parts[1]
            base = field_type.rstrip("?")
            if base in PRISMA_TYPES:
                sql_type = PRISMA_TYPES[base]
            elif base in enums:
                sql_type = "VARCHAR"
            else:
                continue
            attrs = " ".join(parts[2:])
            column_map = re.search(r'@map\(\s*["\']([^"\']+)["\']\s*\)', attrs)
            if column_map:
                field_name = column_map.group(1)
            primary = "@id" in attrs
            columns.append(Column(
                name=field_name,
                sql_type=sql_type,
                nullable=field_type.endswith("?") and not primary,
                primary=primary,
                unique="@unique" in attrs,
                auto="autoincrement()" in attrs,
                has_default="@default" in attrs,
            ))
        columns = [c for c in columns if IDENTIFIER.match(c.name)]
        if columns and IDENTIFIER.match(table_name):
            tables[table_name.lower()] = Table(table_name, columns)
    return tables


def parse_schema(content, extension):
    extension = extension.lower().lstrip(".")
    if extension == "prisma":
        return parse_prisma(content)
    if extension == "sql":
        return parse_sql(content)
    from .model_parsers import parse_model_source

    return parse_model_source(content, extension)


def find_table(tables, name):
    return tables.get((name or "").lower())
