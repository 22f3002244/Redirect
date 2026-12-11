import ast
import re
import textwrap

from .schema import Column, Table, IDENTIFIER


TYPE_NAMES = {
    "int": "INTEGER",
    "integer": "INTEGER",
    "int2": "SMALLINT",
    "int4": "INTEGER",
    "int8": "BIGINT",
    "smallint": "SMALLINT",
    "short": "SMALLINT",
    "bigint": "BIGINT",
    "biginteger": "BIGINT",
    "long": "BIGINT",
    "serial": "SERIAL",
    "tinyint": "TINYINT",
    "bigintegerfield": "BIGINT",
    "autofield": "INTEGER",
    "bigautofield": "BIGINT",
    "float": "FLOAT",
    "real": "REAL",
    "double": "DOUBLE",
    "decimal": "DECIMAL",
    "numeric": "NUMERIC",
    "bool": "BOOLEAN",
    "boolean": "BOOLEAN",
    "string": "VARCHAR",
    "str": "VARCHAR",
    "char": "CHAR",
    "varchar": "VARCHAR",
    "nvarchar": "NVARCHAR",
    "nchar": "NCHAR",
    "charfield": "VARCHAR",
    "emailfield": "VARCHAR",
    "textfield": "TEXT",
    "text": "TEXT",
    "uuid": "UUID",
    "datetime": "TIMESTAMP",
    "datetimefield": "TIMESTAMP",
    "date": "DATE",
    "datefield": "DATE",
    "time": "TIME",
    "json": "JSON",
    "jsonfield": "JSON",
    "jsonb": "JSONB",
    "bytes": "BLOB",
    "binary": "BLOB",
    "byte[]": "BLOB",
    "guid": "UUID",
    "datetimeoffset": "TIMESTAMP",
}


def _type_name(value):
    if not value:
        return "TEXT"
    name = str(value).split(".")[-1].strip().lower()
    name = re.sub(r"\(.*", "", name)
    if name in TYPE_NAMES:
        return TYPE_NAMES[name]
    return str(value).split(".")[-1].upper()


def _snake_case(value):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value).lower()


def _plural_table_name(value):
    name = _snake_case(value)
    if name.endswith("s"):
        return name
    if name.endswith("y") and len(name) > 1 and name[-2] not in "aeiou":
        return name[:-1] + "ies"
    if name.endswith(("x", "z", "ch", "sh")):
        return name + "es"
    return name + "s"


def _name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name(node.value) + "." + node.attr
    if isinstance(node, ast.Subscript):
        return _name(node.value)
    if isinstance(node, ast.Call):
        return _name(node.func)
    return ""


def _literal(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Name, ast.Attribute, ast.Call)):
        return _name(node)
    return None


def _python_models(content):
    try:
        tree = ast.parse(textwrap.dedent(content))
    except SyntaxError:
        return {}

    tables = {}
    for model in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        table_name = None
        app_label = None
        columns = []
        is_django = any(_name(base).endswith("Model") for base in model.bases)

        for node in model.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = node.value
                annotation = node.annotation if isinstance(node, ast.AnnAssign) else None
                for target in targets:
                    if not isinstance(target, ast.Name):
                        continue
                    if target.id == "__tablename__":
                        table_name = _literal(value)
                        continue
                    column = _python_column(target.id, value, annotation, is_django)
                    if column:
                        columns.append(column)
            elif isinstance(node, ast.ClassDef) and node.name == "Meta":
                for setting in node.body:
                    if isinstance(setting, (ast.Assign, ast.AnnAssign)):
                        targets = setting.targets if isinstance(setting, ast.Assign) else [setting.target]
                        if any(isinstance(target, ast.Name) and target.id == "db_table" for target in targets):
                            table_name = _literal(setting.value)
                        elif any(isinstance(target, ast.Name) and target.id == "app_label" for target in targets):
                            app_label = _literal(setting.value)

        columns = [column for column in columns if IDENTIFIER.match(column.name)]
        if not columns:
            continue
        implicit_django_pk = is_django and not any(column.primary for column in columns)
        if implicit_django_pk:
            columns.insert(0, Column("id", "INTEGER", nullable=False, primary=True, auto=True))
        if not table_name and not is_django:
            continue
        inferred_table_name = not table_name
        if not table_name and is_django and app_label:
            table_name = f"{app_label}_{_snake_case(model.name)}"
        table_name = table_name or _snake_case(model.name)
        notes = []
        if implicit_django_pk:
            notes.append(
                "Django's implicit primary key is inferred as an integer; verify it against DEFAULT_AUTO_FIELD."
            )
        if is_django and inferred_table_name and not app_label:
            notes.append(
                "Django's default table name includes its app label; verify it or set Meta.db_table."
            )
        if IDENTIFIER.match(str(table_name)):
            tables[str(table_name).lower()] = Table(str(table_name), columns, notes)
    return tables


def _python_column(name, value, annotation, is_django):
    if not isinstance(value, ast.Call):
        return None

    call_name = _name(value.func).split(".")[-1]
    django_field = call_name.endswith("Field") or call_name in {
        "AutoField", "BigAutoField", "ForeignKey", "OneToOneField"
    }
    if call_name not in {"Column", "mapped_column"} and not django_field:
        return None

    args = list(value.args)
    keywords = {keyword.arg: _literal(keyword.value) for keyword in value.keywords if keyword.arg}
    field_name = keywords.get("db_column", name)
    primary = bool(keywords.get("primary_key", False))
    auto = bool(keywords.get("autoincrement", False)) or call_name in {"AutoField", "BigAutoField"}

    type_node = None
    for arg in args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            field_name = field_name if is_django else arg.value
            continue
        type_node = arg
        break
    type_name = _name(type_node).split(".")[-1] if type_node else ""
    if annotation and not type_name:
        annotated = annotation
        while isinstance(annotated, ast.Subscript):
            annotated = annotated.slice
        type_name = _name(annotated)
    sql_type = _type_name(type_name)

    if call_name in {"ForeignKey", "OneToOneField"}:
        field_name = name + "_id"
        sql_type = "INTEGER"
    nullable_value = keywords.get("null") if django_field else keywords.get("nullable")
    nullable = bool(nullable_value) if nullable_value is not None else (False if django_field else True)
    if primary:
        nullable = False
    has_default = "default" in keywords or "server_default" in keywords
    auto = auto or sql_type in {"SERIAL", "BIGSERIAL"}
    return Column(
        name=str(field_name),
        sql_type=sql_type,
        nullable=nullable,
        primary=primary,
        unique=bool(keywords.get("unique", False)),
        auto=auto,
        has_default=has_default,
    )


def _find_block(source, opening):
    depth = 0
    quote = None
    escaped = False
    index = opening
    while index < len(source):
        char = source[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char in {"'", '"', "`"}:
            quote = char
        elif source.startswith("//", index):
            end = source.find("\n", index)
            index = len(source) if end == -1 else end
        elif source.startswith("/*", index):
            end = source.find("*/", index + 2)
            index = len(source) if end == -1 else end + 1
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[opening + 1:index]
        index += 1
    return ""


def _split_top_level(value, separator=","):
    parts = []
    start = 0
    stack = []
    quote = None
    escaped = False
    index = 0
    closing = {")": "(", "]": "[", "}": "{"}
    while index < len(value):
        char = value[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char in {"'", '"', "`"}:
            quote = char
        elif char in "([{":
            stack.append(char)
        elif char in ")]}":
            if stack and stack[-1] == closing[char]:
                stack.pop()
        elif char == separator and not stack:
            parts.append(value[start:index].strip())
            start = index + 1
        index += 1
    final = value[start:].strip()
    if final:
        parts.append(final)
    return parts


def _split_property(value):
    parts = _split_top_level(value, ":")
    if len(parts) < 2:
        return None, ""
    return parts[0].strip().strip("'\"`"), ":".join(parts[1:]).strip()


def _first_string(value):
    match = re.search(r"""(['"])(.*?)\1""", value, re.DOTALL)
    return match.group(2) if match else None


def _ts_type(value):
    name = value.split(".")[-1].lower()
    for known, sql_type in TYPE_NAMES.items():
        if name == known:
            return sql_type
    return "TEXT"


def _drizzle_tables(content):
    tables = {}
    pattern = re.compile(
        r"\b(?:pgTable|mysqlTable|sqliteTable)\s*\(\s*(['\"])([A-Za-z_][A-Za-z0-9_]*)\1\s*,\s*\{",
        re.MULTILINE,
    )
    for match in pattern.finditer(content):
        opening = content.find("{", match.start(), match.end())
        body = _find_block(content, opening)
        if not body:
            continue
        columns = []
        for definition in _split_top_level(body):
            field_name, expression = _split_property(definition)
            if not field_name or not IDENTIFIER.match(field_name):
                continue
            call = re.match(r"([\w$.]+)\s*\((.*?)\)", expression, re.DOTALL)
            if not call:
                continue
            builder = call.group(1).split(".")[-1]
            db_name = _first_string(call.group(2)) or field_name
            modifiers = expression[call.end():]
            if not IDENTIFIER.match(db_name):
                continue
            lower = builder.lower()
            sql_type = _ts_type(builder)
            if lower in {"serial", "bigserial", "increments", "autoincrement"}:
                sql_type = "INTEGER" if lower != "bigserial" else "BIGINT"
            auto = lower in {"serial", "bigserial", "increments", "autoincrement"}
            primary = "primarykey(" in modifiers.lower()
            auto = auto or bool(re.search(r"autoincrement\s*:\s*true", modifiers, re.I))
            has_default = bool(re.search(r"\.default(?:Now)?\s*\(", modifiers, re.I))
            columns.append(Column(
                name=db_name,
                sql_type=sql_type,
                nullable=".notnull(" not in modifiers.lower() and not primary,
                primary=primary,
                unique=".unique(" in modifiers.lower(),
                auto=auto,
                has_default=has_default,
            ))
        if columns:
            table_name = match.group(2)
            tables[table_name.lower()] = Table(table_name, columns)
    return tables


def _typeorm_tables(content):
    tables = {}
    pattern = re.compile(
        r"@Entity(?:\s*\((.*?)\))?\s*(?:(?:export|abstract|default)\s+)*class\s+(\w+)\s*\{",
        re.DOTALL,
    )
    for match in pattern.finditer(content):
        body = _find_block(content, content.find("{", match.start(), match.end()))
        if not body:
            continue
        entity_arg = match.group(1) or ""
        table_name = _first_string(entity_arg)
        if not table_name:
            table_name = re.search(r"\bname\s*:\s*['\"]([^'\"]+)", entity_arg)
            table_name = table_name.group(1) if table_name else _snake_case(match.group(2))
        pending = []
        columns = []
        for line in body.splitlines():
            stripped = line.strip()
            if stripped.startswith("@"):
                pending.append(stripped)
                continue
            prop = re.match(r"(?:(?:public|private|protected|readonly|declare)\s+)*(\w+)\s*[?!]?\s*:\s*([\w\[\]|]+)", stripped)
            if not prop:
                if stripped:
                    pending = []
                continue
            decorators = " ".join(pending)
            pending = []
            if not any(token in decorators for token in ("@Column", "@PrimaryColumn", "@PrimaryGeneratedColumn")):
                continue
            prop_name, prop_type = prop.groups()
            column_name = re.search(r"\bname\s*:\s*['\"]([^'\"]+)", decorators)
            column_name = column_name.group(1) if column_name else prop_name
            type_option = re.search(r"\btype\s*:\s*['\"]([^'\"]+)", decorators)
            sql_type = _type_name(type_option.group(1) if type_option else prop_type)
            primary = "@PrimaryColumn" in decorators or "@PrimaryGeneratedColumn" in decorators
            auto = "@PrimaryGeneratedColumn" in decorators
            nullable_option = re.search(r"\bnullable\s*:\s*(true|false)", decorators, re.I)
            nullable = nullable_option.group(1).lower() == "true" if nullable_option else prop_type.endswith(" | null")
            has_default = bool(re.search(r"\bdefault\s*:", decorators)) or auto
            if IDENTIFIER.match(column_name):
                columns.append(Column(column_name, sql_type, nullable and not primary, primary,
                                      bool(re.search(r"\bunique\s*:\s*true", decorators, re.I)), auto, has_default))
        if columns and IDENTIFIER.match(str(table_name)):
            tables[str(table_name).lower()] = Table(str(table_name), columns)
    return tables


def _sequelize_columns(body):
    columns = []
    for definition in _split_top_level(body):
        field_name, options = _split_property(definition)
        if not field_name or not IDENTIFIER.match(field_name):
            continue
        type_match = re.search(r"(?:type\s*:\s*)?(?:DataTypes|Sequelize)\.(\w+)", options)
        if not type_match:
            type_match = re.match(r"\s*(?:DataTypes|Sequelize)\.(\w+)", options)
        sql_type = _type_name(type_match.group(1) if type_match else "TEXT")
        primary = bool(re.search(r"\bprimaryKey\s*:\s*true", options, re.I))
        auto = bool(re.search(r"\bautoIncrement\s*:\s*true", options, re.I))
        nullable_match = re.search(r"\ballowNull\s*:\s*(true|false)", options, re.I)
        nullable = nullable_match.group(1).lower() != "false" if nullable_match else True
        has_default = bool(re.search(r"\bdefaultValue\s*:", options, re.I))
        columns.append(Column(field_name, sql_type, nullable and not primary, primary,
                              bool(re.search(r"\bunique\s*:\s*true", options, re.I)), auto, has_default))
    return columns


def _sequelize_tables(content):
    tables = {}
    define_pattern = re.compile(r"\bsequelize\.define\s*\(\s*(['\"])([A-Za-z_]\w*)\1\s*,\s*\{")
    for match in define_pattern.finditer(content):
        opening = content.find("{", match.start(), match.end())
        body = _find_block(content, opening)
        columns = _sequelize_columns(body)
        tail = content[opening + len(body) + 2:opening + len(body) + 300]
        table_match = re.search(r"\btableName\s*:\s*['\"]([A-Za-z_]\w*)", tail)
        name = table_match.group(1) if table_match else _plural_table_name(match.group(2))
        notes = [] if table_match else [
            "Sequelize table names can be customized; verify the inferred pluralized name."
        ]
        if not any(column.primary for column in columns):
            columns.insert(0, Column("id", "INTEGER", nullable=False, primary=True, auto=True))
            notes.append("Sequelize's implicit id is inferred as an auto-incrementing integer.")
        if columns and IDENTIFIER.match(name):
            tables[name.lower()] = Table(name, columns, notes)

    model_pattern = re.compile(r"\bclass\s+(\w+)\s+extends\s+Model\b")
    for model in model_pattern.finditer(content):
        init = re.search(r"\.init\s*\(\s*\{", content[model.end():])
        if not init:
            continue
        opening = content.find("{", model.end() + init.start(), model.end() + init.end())
        body = _find_block(content, opening)
        columns = _sequelize_columns(body)
        tail = content[opening + len(body) + 2:opening + len(body) + 500]
        table_match = re.search(r"\btableName\s*:\s*['\"]([A-Za-z_]\w*)", tail)
        name = table_match.group(1) if table_match else _plural_table_name(model.group(1))
        notes = [] if table_match else [
            "Sequelize table names can be customized; verify the inferred pluralized name."
        ]
        if not any(column.primary for column in columns):
            columns.insert(0, Column("id", "INTEGER", nullable=False, primary=True, auto=True))
            notes.append("Sequelize's implicit id is inferred as an auto-incrementing integer.")
        if columns and IDENTIFIER.match(name):
            tables[name.lower()] = Table(name, columns, notes)
    return tables


def _csharp_tables(content):
    tables = {}
    pattern = re.compile(
        r"((?:\s*\[[^\]]+\]\s*)*)(?:(?:public|internal|partial|sealed|abstract)\s+)*class\s+(\w+)(?:\s*:\s*([\w.,<> ]+))?\s*\{",
        re.MULTILINE,
    )
    for match in pattern.finditer(content):
        body = _find_block(content, content.find("{", match.start(), match.end()))
        if not body:
            continue
        class_attributes, class_name, base_classes = match.groups()
        if base_classes and "DbContext" in base_classes.split(","):
            continue
        table_match = re.search(r"\[Table\(\s*['\"]([^'\"]+)", class_attributes)
        dbset_match = re.search(rf"\bDbSet\s*<\s*{re.escape(class_name)}\s*>\s+(\w+)", content)
        table_name = (
            table_match.group(1)
            if table_match
            else dbset_match.group(1) if dbset_match
            else _snake_case(class_name)
        )
        pending = []
        columns = []
        for line in body.splitlines():
            stripped = line.strip()
            if stripped.startswith("["):
                pending.append(stripped)
                continue
            prop = re.match(
                r"(?:public|protected)\s+(?:virtual\s+)?(?:required\s+)?([\w?<>]+)\s+(\w+)\s*\{\s*get;",
                stripped,
            )
            if not prop:
                if stripped:
                    pending = []
                continue
            attrs = " ".join(pending)
            pending = []
            prop_type, prop_name = prop.groups()
            column_match = re.search(r"\[Column\(\s*['\"]([^'\"]+)", attrs)
            column_name = column_match.group(1) if column_match else prop_name
            type_match = re.search(r"\bTypeName\s*=\s*['\"]([^'\"]+)", attrs)
            sql_type = _type_name(type_match.group(1) if type_match else prop_type.rstrip("?<>"))
            primary = "[Key" in attrs
            auto = primary and ("DatabaseGenerated" in attrs or prop_name.lower() == "id")
            nullable = prop_type.endswith("?") and not primary
            if "[Required" in attrs:
                nullable = False
            has_default = "DatabaseGenerated" in attrs
            if IDENTIFIER.match(column_name):
                columns.append(Column(column_name, sql_type, nullable, primary, False, auto, has_default))
        notes = [] if table_match or dbset_match else [
            "EF Core may derive table names from DbSet properties; verify the inferred name."
        ]
        if columns and IDENTIFIER.match(table_name):
            tables[table_name.lower()] = Table(table_name, columns, notes)
    return tables


def parse_model_source(content, extension):
    extension = extension.lower().lstrip(".")
    if extension == "py":
        return _python_models(content)
    if extension in {"ts", "js"}:
        tables = {}
        for parser in (_drizzle_tables, _typeorm_tables, _sequelize_tables):
            tables.update(parser(content))
        return tables
    if extension == "cs":
        return _csharp_tables(content)
    return {}
