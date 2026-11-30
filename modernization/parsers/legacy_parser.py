"""Deterministic static parser for the frozen late-1988 mainframe workload."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def _strip_cobol_line(raw: str) -> tuple[bool, str]:
    """Return (is_comment, code_area) for fixed-format 80-column COBOL."""
    if len(raw) >= 7 and raw[6] == "*":
        return True, raw[7:72]
    return False, raw[7:72] if len(raw) > 7 else raw


def parse_cobol(path: Path, rel_path: str) -> dict[str, Any]:
    """Parse COBOL program structure, paragraphs, PERFORMs, COPYs, and EXEC blocks."""
    lines = path.read_text(encoding="ascii").splitlines()
    program_id = path.stem
    paragraphs: list[dict[str, Any]] = []
    copybooks: list[dict[str, Any]] = []
    performs: list[dict[str, Any]] = []
    exec_blocks: list[dict[str, Any]] = []

    in_procedure = False
    current_para: dict[str, Any] | None = None
    in_exec: dict[str, Any] | None = None

    for idx, raw in enumerate(lines, start=1):
        is_comment, body = _strip_cobol_line(raw)
        if is_comment:
            continue
        stripped = body.strip()
        if not stripped:
            continue

        pid_match = re.match(r"PROGRAM-ID\.\s+([A-Z0-9-]+)\.", stripped)
        if pid_match:
            program_id = pid_match.group(1)

        if stripped.startswith("PROCEDURE DIVISION"):
            in_procedure = True
            continue

        copy_match = re.search(r"\bCOPY\s+([A-Z0-9-]+)\.", stripped)
        if copy_match:
            copybooks.append({"name": copy_match.group(1), "line": idx, "source": rel_path})

        if in_procedure and len(raw) > 7 and raw[7] != " " and stripped.endswith(".") and " " not in stripped[:-1]:
            if current_para is not None:
                current_para["end_line"] = idx - 1
            current_para = {
                "name": stripped[:-1],
                "start_line": idx,
                "end_line": idx,
                "performs": [],
            }
            paragraphs.append(current_para)
            continue

        if in_procedure:
            for perf in re.findall(r"\bPERFORM\s+([A-Z0-9-]+)\b", stripped):
                performs.append(
                    {
                        "from_paragraph": current_para["name"] if current_para else "MAIN",
                        "to_paragraph": perf,
                        "line": idx,
                    }
                )
                if current_para is not None and perf not in current_para["performs"]:
                    current_para["performs"].append(perf)

        if in_exec is None:
            exec_start = re.search(r"\bEXEC\s+(SQL|CICS|DLI)\b(.*)$", stripped)
            if exec_start:
                kind = exec_start.group(1)
                tail = exec_start.group(2).strip()
                if "END-EXEC" in tail:
                    stmt = tail.split("END-EXEC", 1)[0].strip()
                    exec_blocks.append(
                        {
                            "kind": kind,
                            "statement": " ".join(stmt.split()),
                            "start_line": idx,
                            "end_line": idx,
                            "paragraph": current_para["name"] if current_para else "WORKING-STORAGE",
                        }
                    )
                else:
                    in_exec = {
                        "kind": kind,
                        "parts": [tail] if tail else [],
                        "start_line": idx,
                        "paragraph": current_para["name"] if current_para else "WORKING-STORAGE",
                    }
        else:
            if "END-EXEC" in stripped:
                before = stripped.split("END-EXEC", 1)[0].strip()
                if before:
                    in_exec["parts"].append(before)
                exec_blocks.append(
                    {
                        "kind": in_exec["kind"],
                        "statement": " ".join(" ".join(in_exec["parts"]).split()),
                        "start_line": in_exec["start_line"],
                        "end_line": idx,
                        "paragraph": in_exec["paragraph"],
                    }
                )
                in_exec = None
            else:
                in_exec["parts"].append(stripped)

    if current_para is not None:
        current_para["end_line"] = len(lines)

    return {
        "program_id": program_id,
        "source": rel_path,
        "line_count": len(lines),
        "copybooks": copybooks,
        "paragraphs": paragraphs,
        "performs": performs,
        "exec_blocks": exec_blocks,
    }


def parse_copybook(path: Path, rel_path: str) -> dict[str, Any]:
    """Extract level-01/05/10 field declarations from a COBOL copybook."""
    lines = path.read_text(encoding="ascii").splitlines()
    fields: list[dict[str, Any]] = []
    for idx, raw in enumerate(lines, start=1):
        is_comment, body = _strip_cobol_line(raw)
        if is_comment:
            continue
        match = re.match(r"^\s*(\d{2})\s+([A-Z0-9-]+)(?:\s+PIC\s+([^\s.]+)(?:\s+(COMP(?:-3)?))?)?", body)
        if match:
            level, name, pic, usage = match.groups()
            fields.append(
                {
                    "level": level,
                    "name": name,
                    "pic": pic or "",
                    "usage": usage or "",
                    "line": idx,
                }
            )
    return {"name": path.stem, "source": rel_path, "field_count": len(fields), "fields": fields}


def parse_bms(path: Path, rel_path: str) -> dict[str, Any]:
    """Parse BMS DFHMSD/DFHMDI/DFHMDF definitions."""
    lines = path.read_text(encoding="ascii").splitlines()
    mapset = path.stem
    maps: list[str] = []
    named_fields: list[dict[str, Any]] = []
    for idx, raw in enumerate(lines, start=1):
        if raw.startswith("*"):
            continue
        msd = re.match(r"^([A-Z0-9]+)\s+DFHMSD\b", raw)
        if msd and msd.group(1):
            mapset = msd.group(1)
        mdi = re.match(r"^([A-Z0-9]+)\s+DFHMDI\b", raw)
        if mdi:
            maps.append(mdi.group(1))
        mdf = re.match(r"^([A-Z0-9]+)\s+DFHMDF\b(.*)$", raw)
        if mdf:
            length_m = re.search(r"LENGTH=(\d+)", mdf.group(2))
            pos_m = re.search(r"POS=\((\d+),(\d+)\)", mdf.group(2))
            named_fields.append(
                {
                    "name": mdf.group(1),
                    "length": int(length_m.group(1)) if length_m else 0,
                    "pos": [int(pos_m.group(1)), int(pos_m.group(2))] if pos_m else [],
                    "line": idx,
                }
            )
    return {"mapset": mapset, "maps": maps, "source": rel_path, "fields": named_fields}


def parse_db2_ddl(path: Path, rel_path: str) -> dict[str, Any]:
    """Parse CREATE TABLE and CREATE INDEX definitions from DB2 DDL."""
    text = path.read_text(encoding="ascii")
    tables: list[dict[str, Any]] = []
    indexes: list[dict[str, Any]] = []

    for match in re.finditer(r"CREATE TABLE\s+([\w.]+)\s*\((.*?)\)\s*IN\s+([\w.]+);", text, re.S):
        name, body, tablespace = match.groups()
        columns = []
        fks = []
        for line in body.splitlines():
            s = line.strip().rstrip(",")
            col_m = re.match(r"^\(?([A-Z_]+)\s+(CHAR\(\d+\)|DECIMAL\(\d+,\d+\)|DATE|INTEGER)\b", s)
            if col_m:
                columns.append({"name": col_m.group(1), "type": col_m.group(2)})
            fk_m = re.search(r"REFERENCES\s+([\w.]+)", s)
            if fk_m:
                fks.append(fk_m.group(1))
        tables.append({"name": name, "tablespace": tablespace, "columns": columns, "foreign_keys": fks})

    for match in re.finditer(r"CREATE\s+(UNIQUE\s+)?INDEX\s+([\w.]+)\s+ON\s+([\w.]+)\s*\(([^)]+)\);", text, re.S):
        unique, idx_name, tbl_name, cols = match.groups()
        indexes.append(
            {
                "name": idx_name,
                "table": tbl_name,
                "unique": bool(unique),
                "columns": [c.strip() for c in cols.split(",")],
            }
        )
    return {"source": rel_path, "tables": tables, "indexes": indexes}


def parse_ims_dbd(path: Path, rel_path: str) -> dict[str, Any]:
    """Parse IMS DBD segments and key fields."""
    text = path.read_text(encoding="ascii")
    dbd_m = re.search(r"DBD\s+NAME=([A-Z0-9]+),ACCESS=([A-Z0-9]+)", text)
    segments = [
        {"name": m.group(1), "parent": m.group(2), "bytes": int(m.group(3))}
        for m in re.finditer(r"SEGM\s+NAME=([A-Z0-9]+),PARENT=([A-Z0-9]+),BYTES=(\d+)", text)
    ]
    fields = [
        {"name": m.group(1), "bytes": int(m.group(2)), "start": int(m.group(3))}
        for m in re.finditer(r"FIELD\s+NAME=\(([A-Z0-9]+),[^)]+\),BYTES=(\d+),START=(\d+)", text)
    ]
    return {
        "source": rel_path,
        "dbd_name": dbd_m.group(1) if dbd_m else path.stem,
        "access": dbd_m.group(2) if dbd_m else "",
        "segments": segments,
        "fields": fields,
    }


def parse_ims_psb(path: Path, rel_path: str) -> dict[str, Any]:
    """Parse IMS PSB definition."""
    text = path.read_text(encoding="ascii")
    pcb_m = re.search(r"PCB\s+TYPE=DB,DBDNAME=([A-Z0-9]+),PROCOPT=([A-Z]+),KEYLEN=(\d+)", text)
    psb_m = re.search(r"PSBGEN\s+LANG=([A-Z]+),PSBNAME=([A-Z0-9]+)", text)
    sensegs = [
        {"name": m.group(1), "parent": m.group(2)}
        for m in re.finditer(r"SENSEG\s+NAME=([A-Z0-9]+),PARENT=([A-Z0-9]+)", text)
    ]
    return {
        "source": rel_path,
        "psb_name": psb_m.group(2) if psb_m else path.stem,
        "dbd_name": pcb_m.group(1) if pcb_m else "",
        "procopt": pcb_m.group(2) if pcb_m else "",
        "keylen": int(pcb_m.group(3)) if pcb_m else 0,
        "sensegs": sensegs,
    }


def parse_jcl(path: Path, rel_path: str) -> dict[str, Any]:
    """Parse JCL job name, EXEC steps, and DB2 BIND PLAN directives."""
    lines = path.read_text(encoding="ascii").splitlines()
    job_name = path.stem
    steps: list[dict[str, Any]] = []
    binds: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        jm = re.match(r"^//([A-Z0-9@#$]+)\s+JOB\b", line)
        if jm:
            job_name = jm.group(1)
        em = re.match(r"^//([A-Z0-9@#$]+)\s+EXEC\s+([^,\s]+)(?:,(.*))?", line)
        if em:
            steps.append({"step": em.group(1), "target": em.group(2), "params": (em.group(3) or "").strip(), "line": idx})
        bm = re.search(r"BIND\s+PLAN\(([A-Z0-9]+)\)\s+MEMBER\(([A-Z0-9]+)\)", line)
        if bm:
            iso_m = re.search(r"ISOLATION\(([A-Z]+)\)", lines[idx] if idx < len(lines) else "")
            binds.append({"plan": bm.group(1), "member": bm.group(2), "isolation": iso_m.group(1) if iso_m else "", "line": idx})
    return {"source": rel_path, "job_name": job_name, "steps": steps, "db2_binds": binds}


def build_dependency_graph(repo_root: Path, programs_filter: list[str] | None = None) -> dict[str, Any]:
    """Build a complete deterministic dependency graph directly from frozen legacy artifacts."""
    legacy_root = repo_root / "evidence" / "baseline" / "original" / "legacy"
    if not legacy_root.exists():
        legacy_root = repo_root / "legacy"

    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []

    def add_node(node_id: str, kind: str, **attrs: Any) -> None:
        if node_id not in nodes:
            nodes[node_id] = {"id": node_id, "kind": kind, **attrs}

    def add_edge(src: str, dst: str, relation: str, source_file: str, line: int | None = None) -> None:
        edge = {"source": src, "target": dst, "relation": relation, "evidence_file": source_file}
        if line is not None:
            edge["line"] = line
        if edge not in edges:
            edges.append(edge)

    ddl = parse_db2_ddl(legacy_root / "db2" / "PORTDDL.sql", "legacy/db2/PORTDDL.sql")
    for tbl in ddl["tables"]:
        add_node(tbl["name"], "db2_table", source="legacy/db2/PORTDDL.sql", columns=len(tbl["columns"]))
        for fk in tbl["foreign_keys"]:
            add_edge(tbl["name"], fk, "FOREIGN_KEY_REFERENCES", "legacy/db2/PORTDDL.sql")
    for idx_info in ddl["indexes"]:
        add_node(idx_info["name"], "db2_index", unique=idx_info["unique"], source="legacy/db2/PORTDDL.sql")
        add_edge(idx_info["name"], idx_info["table"], "INDEXES", "legacy/db2/PORTDDL.sql")

    dbd = parse_ims_dbd(legacy_root / "ims" / "COLLDB.dbd", "legacy/ims/COLLDB.dbd")
    add_node(dbd["dbd_name"], "ims_dbd", access=dbd["access"], source=dbd["source"])
    for seg in dbd["segments"]:
        add_node(seg["name"], "ims_segment", bytes=seg["bytes"], source=dbd["source"])
        add_edge(dbd["dbd_name"], seg["name"], "DEFINES_SEGMENT", dbd["source"])
        if seg["parent"] != "0":
            add_edge(seg["name"], seg["parent"], "CHILD_OF", dbd["source"])

    psb = parse_ims_psb(legacy_root / "ims" / "COLLPSB.psb", "legacy/ims/COLLPSB.psb")
    add_node(psb["psb_name"], "ims_psb", procopt=psb["procopt"], keylen=psb["keylen"], source=psb["source"])
    add_edge(psb["psb_name"], psb["dbd_name"], "ACCESSES_DBD", psb["source"])

    for bms_path in sorted((legacy_root / "bms").glob("*.bms")):
        bms = parse_bms(bms_path, f"legacy/bms/{bms_path.name}")
        add_node(bms["mapset"], "bms_mapset", maps=bms["maps"], source=bms["source"])

    for cpy_path in sorted((legacy_root / "copybooks").glob("*.cpy")):
        cpy = parse_copybook(cpy_path, f"legacy/copybooks/{cpy_path.name}")
        add_node(cpy["name"], "copybook", field_count=cpy["field_count"], source=cpy["source"])

    for jcl_path in sorted((legacy_root / "jcl").glob("*.jcl")):
        jcl = parse_jcl(jcl_path, f"legacy/jcl/{jcl_path.name}")
        add_node(jcl["job_name"], "jcl_job", source=jcl["source"], step_count=len(jcl["steps"]))
        for bind in jcl["db2_binds"]:
            plan_id = f"PLAN:{bind['plan']}"
            add_node(plan_id, "db2_plan", isolation=bind["isolation"], source=jcl["source"])
            add_edge(jcl["job_name"], plan_id, "BINDS_PLAN", jcl["source"], bind["line"])
            add_edge(plan_id, bind["member"], "BOUND_TO_PROGRAM", jcl["source"], bind["line"])

    entry_points = {"CUSTMNT": "CMNT", "DEBTBRW": "DBRW"}
    parsed_programs: list[dict[str, Any]] = []
    for cbl_path in sorted((legacy_root / "cobol").glob("*.cbl")):
        if programs_filter and cbl_path.stem not in programs_filter:
            continue
        prog = parse_cobol(cbl_path, f"legacy/cobol/{cbl_path.name}")
        parsed_programs.append(prog)
        pid = prog["program_id"]
        add_node(pid, "cobol_program", source=prog["source"], line_count=prog["line_count"])
        if pid in entry_points:
            tx = entry_points[pid]
            add_node(tx, "cics_transaction", program=pid)
            add_edge(tx, pid, "INVOKES_PROGRAM", "specifications/dependencies.md")

        for cpy in prog["copybooks"]:
            if cpy["name"] == "DFHAID":
                add_node("DFHAID", "cics_copybook", source="CICS.COPYLIB")
            add_edge(pid, cpy["name"], "INCLUDES_COPYBOOK", prog["source"], cpy["line"])

        for eb in prog["exec_blocks"]:
            stmt = eb["statement"]
            kind = eb["kind"]
            if kind == "SQL":
                inc = re.match(r"INCLUDE\s+([A-Z0-9-]+)", stmt)
                if inc:
                    target = inc.group(1)
                    if target == "SQLCA":
                        add_node("SQLCA", "db2_copybook", source="DB2.DSNSAMP")
                    add_edge(pid, target, "SQL_INCLUDE", prog["source"], eb["start_line"])
                for tbl in re.findall(r"\bPORT\.(CUSTOMER|CARD_ACCOUNT)\b", stmt):
                    tbl_id = f"PORT.{tbl}"
                    rel = (
                        "SQL_INSERT" if stmt.startswith("INSERT")
                        else "SQL_UPDATE" if stmt.startswith("UPDATE")
                        else "SQL_READ"
                    )
                    add_edge(pid, tbl_id, rel, prog["source"], eb["start_line"])
            elif kind == "CICS":
                ms_m = re.search(r"MAPSET\('([A-Z0-9]+)'\)", stmt)
                if ms_m:
                    add_edge(pid, ms_m.group(1), "USES_MAPSET", prog["source"], eb["start_line"])
                if "SYNCPOINT" in stmt:
                    add_node("CICS_SYNCPOINT", "cics_service")
                    add_edge(pid, "CICS_SYNCPOINT", "TRANSACTION_CONTROL", prog["source"], eb["start_line"])
                if "ABEND" in stmt:
                    add_node("ABEND:CMRB", "cics_abend")
                    add_edge(pid, "ABEND:CMRB", "ABENDS_ON_ROLLBACK_FAIL", prog["source"], eb["start_line"])
            elif kind == "DLI":
                psb_m = re.search(r"PSB\(([A-Z0-9]+)\)", stmt)
                if psb_m:
                    add_edge(pid, psb_m.group(1), "SCHEDULES_PSB", prog["source"], eb["start_line"])
                seg_m = re.search(r"SEGMENT\(([A-Z0-9]+)\)", stmt)
                if seg_m:
                    add_edge(pid, seg_m.group(1), "READS_IMS_SEGMENT", prog["source"], eb["start_line"])

    node_list = sorted(nodes.values(), key=lambda n: (n["kind"], n["id"]))
    return {
        "programs_scope": [p["program_id"] for p in parsed_programs],
        "nodes": node_list,
        "edges": edges,
        "parsed_details": {
            "programs": parsed_programs,
            "db2_ddl": ddl,
            "ims_dbd": dbd,
            "ims_psb": psb,
        },
        "summary": {
            "node_count": len(node_list),
            "edge_count": len(edges),
            "shared_data_stores": ["PORT.CUSTOMER", "PORT.CARD_ACCOUNT", "COLLDB"],
        },
    }
