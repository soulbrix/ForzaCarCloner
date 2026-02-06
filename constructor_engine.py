# constructor_engine.py
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CONSTRUCTOR_VERSION = "v0.13.0"


@dataclass
class ApplyReport:
    target_car_id: int
    donor_car_id: int
    donor_source: Path
    subsystem: str
    level: int
    rows_written: Dict[str, int]
    notes: List[str]


# -----------------------------
# DB helpers
# -----------------------------

def _connect(p: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(p))
    con.row_factory = sqlite3.Row
    return con


def _list_tables(cur: sqlite3.Cursor) -> List[str]:
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    return [r[0] for r in cur.fetchall()]


def _table_info(cur: sqlite3.Cursor, table: str):
    cur.execute(f"PRAGMA table_info('{table}')")
    return cur.fetchall()


def _cols(info) -> List[str]:
    return [r[1] for r in info]


def _pk_col(info) -> Optional[str]:
    for cid, name, typ, notnull, dflt, pkflag in info:
        if pkflag:
            return name
    return None


def _safe_int(x) -> Optional[int]:
    try:
        return int(x)
    except Exception:
        return None


def _table_exists(cur: sqlite3.Cursor, table: str) -> bool:
    return table in set(_list_tables(cur))


def _find_first_table(cur: sqlite3.Cursor, candidates: List[str]) -> Optional[str]:
    tables = set(_list_tables(cur))
    for t in candidates:
        if t in tables:
            return t
    return None


def _row_exists(cur: sqlite3.Cursor, table: str, pk: str, pk_val: int) -> bool:
    cur.execute(f'SELECT 1 FROM "{table}" WHERE "{pk}"=? LIMIT 1', (pk_val,))
    return cur.fetchone() is not None


def _alloc_id_in_block(cur: sqlite3.Cursor, table: str, pk: str, start: int, block: int = 1000) -> int:
    """
    Finds a free PK value in [start, start+block). If full, returns start+block.
    """
    for cand in range(start, start + block):
        if not _row_exists(cur, table, pk, cand):
            return cand
    return start + block


def _insert_row(cur: sqlite3.Cursor, table: str, cols: List[str], vals: List[Any], auto_drop_id: bool):
    info = _table_info(cur, table)
    cols_t = _cols(info)
    pk = _pk_col(info)
    auto_pk = False
    if pk and pk.lower() == "id":
        # if there is exactly one PK and it's Id INTEGER, treat as auto
        pk_cols = [r[1] for r in info if r[5]]
        if len(pk_cols) == 1:
            for cid, name, typ, notnull, dflt, pkflag in info:
                if pkflag and name == pk and (typ or "").strip().upper() == "INTEGER":
                    auto_pk = True

    preserve_id_tables = {"Data_Car", "Data_CarBody", "Data_Engine"}
    if auto_pk and auto_drop_id and "Id" in cols and table not in preserve_id_tables:
        i = cols.index("Id")
        cols = cols[:i] + cols[i + 1 :]
        vals = vals[:i] + vals[i + 1 :]

    placeholders = ",".join(["?"] * len(cols))
    cols_sql = ",".join([f'"{c}"' for c in cols])
    cur.execute(f'INSERT INTO "{table}" ({cols_sql}) VALUES ({placeholders})', vals)


def _copy_row_by_pk(
    cur_src: sqlite3.Cursor,
    cur_dst: sqlite3.Cursor,
    table: str,
    pk_col: str,
    old_id: int,
    new_id: int,
    id_rewrites: Dict[str, int],
    base_old: int,
    base_new: int,
    rewrite_base_ids: bool,
) -> bool:
    """
    Copies row table(pk=old_id) -> table(pk=new_id).
    Also rewrites known columns + optionally rewrites any *ID-like cols in base block.
    """
    if not _table_exists(cur_dst, table):
        return False
    if not _table_exists(cur_src, table):
        return False

    info_s = _table_info(cur_src, table)
    info_d = _table_info(cur_dst, table)
    cols_s = _cols(info_s)
    cols_d = _cols(info_d)

    cur_src.execute(f'SELECT * FROM "{table}" WHERE "{pk_col}"=?', (old_id,))
    r = cur_src.fetchone()
    if not r:
        return False

    src_map = {c: r[c] for c in cols_s if c in r.keys()}
    ins_cols = [c for c in cols_d if c in src_map]
    ins_vals = [src_map[c] for c in ins_cols]

    if pk_col in ins_cols:
        ins_vals[ins_cols.index(pk_col)] = new_id

    # explicit rewrites
    for c, v in id_rewrites.items():
        if c in ins_cols:
            ins_vals[ins_cols.index(c)] = v

    # base-block rewrite for ID-like columns
    if rewrite_base_ids:
        for i, c in enumerate(ins_cols):
            if c == "Ordinal":
                continue
            if not (c.lower().endswith("id") or c.lower().endswith("ids")):
                continue
            vi = _safe_int(ins_vals[i])
            if vi is None:
                continue
            if base_old <= vi < base_old + 1000:
                ins_vals[i] = base_new + (vi - base_old)

    # if destination row already exists, replace
    cur_dst.execute(f'DELETE FROM "{table}" WHERE "{pk_col}"=?', (new_id,))
    _insert_row(cur_dst, table, ins_cols, ins_vals, auto_drop_id=True)
    return True


# -----------------------------
# Subsystem detection
# -----------------------------

_SUBSYSTEMS = [
    ("Engine", ["List_UpgradesEngine"]),
    ("SpringDamper", ["List_UpgradeSpringDamper", "List_UpgradesSpringDamper"]),
    ("Transmission", ["List_UpgradeTransmission", "List_UpgradesTransmission"]),
    ("Differential", ["List_UpgradeDifferential", "List_UpgradesDifferential"]),
    ("Brakes", ["List_UpgradeBrakes", "List_UpgradesBrakes"]),
    ("Tires", ["List_UpgradeTires", "List_UpgradesTires"]),
    ("Aero", ["List_UpgradeAero", "List_UpgradesAero"]),
]


def list_supported_subsystems(main_db: Path) -> List[str]:
    con = _connect(main_db)
    cur = con.cursor()
    tables = set(_list_tables(cur))
    con.close()

    out = []
    for name, candidates in _SUBSYSTEMS:
        if any(t in tables for t in candidates):
            out.append(name)
    return out


def _pick_upgrade_table(cur: sqlite3.Cursor, subsystem: str) -> Optional[str]:
    for name, candidates in _SUBSYSTEMS:
        if name.lower() == subsystem.lower():
            t = _find_first_table(cur, candidates)
            return t
    # fallback: try fuzzy match
    tables = _list_tables(cur)
    want = subsystem.lower()
    for t in tables:
        if t.lower().startswith("list_upgrade") and want in t.lower():
            return t
    return None


def _find_level_row(
    cur_src: sqlite3.Cursor,
    upgrade_table: str,
    donor_car_id: int,
    level: int,
) -> Optional[sqlite3.Row]:
    cols = _cols(_table_info(cur_src, upgrade_table))
    if "Ordinal" not in cols:
        return None

    level_col = "Level" if "Level" in cols else ("level" if "level" in cols else None)
    if not level_col:
        # no Level column? choose first row
        cur_src.execute(f'SELECT * FROM "{upgrade_table}" WHERE "Ordinal"=? LIMIT 1', (donor_car_id,))
        return cur_src.fetchone()

    # Prefer exact level row; if none, fall back to IsStock=1 and Level=0
    cur_src.execute(
        f'SELECT * FROM "{upgrade_table}" WHERE "Ordinal"=? AND "{level_col}"=? LIMIT 1',
        (donor_car_id, level),
    )
    r = cur_src.fetchone()
    if r:
        return r

    # fallback stock
    if "IsStock" in cols:
        cur_src.execute(
            f'SELECT * FROM "{upgrade_table}" WHERE "Ordinal"=? AND "IsStock"=1 AND "{level_col}"=0 LIMIT 1',
            (donor_car_id,),
        )
        return cur_src.fetchone()

    cur_src.execute(
        f'SELECT * FROM "{upgrade_table}" WHERE "Ordinal"=? ORDER BY "{level_col}" LIMIT 1',
        (donor_car_id,),
    )
    return cur_src.fetchone()


def _write_level_row(
    cur_dst: sqlite3.Cursor,
    upgrade_table: str,
    target_car_id: int,
    src_row: sqlite3.Row,
    desired_level: int,
) -> int:
    """
    Writes/overwrites the level row for target in upgrade_table based on src_row.
    """
    info = _table_info(cur_dst, upgrade_table)
    cols_d = _cols(info)

    # Source map
    src_map = {k: src_row[k] for k in src_row.keys()}

    # Build insert
    ins_cols = [c for c in cols_d if c in src_map]
    ins_vals = [src_map[c] for c in ins_cols]

    if "Ordinal" in ins_cols:
        ins_vals[ins_cols.index("Ordinal")] = target_car_id

    level_col = "Level" if "Level" in cols_d else ("level" if "level" in cols_d else None)
    if level_col and level_col in ins_cols:
        ins_vals[ins_cols.index(level_col)] = desired_level

    # IsStock behavior: for level 0, set IsStock=1 if it exists; else 0
    if "IsStock" in cols_d and "IsStock" in ins_cols:
        ins_vals[ins_cols.index("IsStock")] = 1 if desired_level == 0 else 0

    # Delete existing target row for that level (or all if no level col)
    if level_col:
        cur_dst.execute(
            f'DELETE FROM "{upgrade_table}" WHERE "Ordinal"=? AND "{level_col}"=?',
            (target_car_id, desired_level),
        )
    else:
        cur_dst.execute(f'DELETE FROM "{upgrade_table}" WHERE "Ordinal"=?', (target_car_id,))

    _insert_row(cur_dst, upgrade_table, ins_cols, ins_vals, auto_drop_id=True)
    return 1


# -----------------------------
# Physics cloning (base-block)
# -----------------------------

def _clone_physics_ids_from_upgrade_row(
    cur_src: sqlite3.Cursor,
    cur_dst: sqlite3.Cursor,
    src_row: sqlite3.Row,
    donor_car_id: int,
    target_car_id: int,
    notes: List[str],
) -> Dict[str, int]:
    """
    Best-effort:
    - For any column ending with 'PhysicsID' (or containing 'PhysicsID'), if its value
      is within donor base block, we clone the row from the matching physics table (if found)
      into target base block and rewrite the ID in the target upgrade row.
    Returns mapping of column->new_id to rewrite in upgrade row.
    """
    rewrites: Dict[str, int] = {}
    donor_base = donor_car_id * 1000
    target_base = target_car_id * 1000

    src_cols = list(src_row.keys())
    phys_cols = [c for c in src_cols if "physicsid" in c.lower()]

    if not phys_cols:
        return rewrites

    # physics table candidates by known patterns
    physics_tables = {
        "SpringDamperPhysics": ["List_SpringDamperPhysics"],
        "AntiSwayPhysics": ["List_AntiSwayPhysics"],
        "TransmissionPhysics": ["List_TransmissionPhysics"],
        "DifferentialPhysics": ["List_DifferentialPhysics"],
        "BrakePhysics": ["List_BrakePhysics"],
        "AeroPhysics": ["List_AeroPhysics"],
        "TireCompound": ["List_TireCompound"],  # not always PhysicsID, but leave it here
    }

    dst_tables = set(_list_tables(cur_dst))

    for c in phys_cols:
        vi = _safe_int(src_row[c])
        if vi is None:
            continue
        if not (donor_base <= vi < donor_base + 1000):
            # likely global/shared id; do not clone
            continue

        # choose new id (same offset) then ensure free
        desired_new = target_base + (vi - donor_base)

        # pick the best physics table to clone from, based on column name
        cname = c.lower()
        table_candidates: List[str] = []
        if "springdamper" in cname:
            table_candidates = physics_tables["SpringDamperPhysics"]
        elif "antisway" in cname:
            table_candidates = physics_tables["AntiSwayPhysics"]
        elif "transmission" in cname:
            table_candidates = physics_tables["TransmissionPhysics"]
        elif "differential" in cname:
            table_candidates = physics_tables["DifferentialPhysics"]
        elif "brake" in cname:
            table_candidates = physics_tables["BrakePhysics"]
        elif "aero" in cname:
            table_candidates = physics_tables["AeroPhysics"]
        elif "tire" in cname:
            table_candidates = physics_tables["TireCompound"]
        else:
            # heuristic: look for any List_*Physics table
            table_candidates = [t for t in dst_tables if t.lower().startswith("list_") and t.lower().endswith("physics")]

        # find existing table
        phys_table = None
        for t in table_candidates:
            if t in dst_tables:
                phys_table = t
                break

        if not phys_table:
            notes.append(f'Could not find physics table for column "{c}" (value {vi}). Kept original ID.')
            continue

        info_dst = _table_info(cur_dst, phys_table)
        pk = _pk_col(info_dst)
        if not pk:
            notes.append(f'Physics table "{phys_table}" has no PK. Skipped cloning for {c}.')
            continue

        # allocate actual new id in target block
        new_id = _alloc_id_in_block(cur_dst, phys_table, pk, desired_new, block=1000)

        ok = _copy_row_by_pk(
            cur_src=cur_src,
            cur_dst=cur_dst,
            table=phys_table,
            pk_col=pk,
            old_id=vi,
            new_id=new_id,
            id_rewrites={},  # base rewrite handles inner references
            base_old=donor_base,
            base_new=target_base,
            rewrite_base_ids=True,
        )
        if ok:
            rewrites[c] = new_id
        else:
            notes.append(f'Failed to clone "{phys_table}" row {vi} for column "{c}". Kept original ID.')

    return rewrites


# -----------------------------
# Public: apply subsystem
# -----------------------------

def apply_subsystem_from_donor(
    main_db: Path,
    donor_source_db: Path,
    target_car_id: int,
    donor_car_id: int,
    subsystem: str,
    level: int,
) -> ApplyReport:
    """
    Applies one subsystem at chosen level from donor car to target car.
    Only edits MAIN.
    """
    con_dst = _connect(main_db)
    cur_dst = con_dst.cursor()

    con_src = _connect(donor_source_db)
    cur_src = con_src.cursor()

    rows_written: Dict[str, int] = {}
    notes: List[str] = []

    # Validate target exists in MAIN
    cur_dst.execute('SELECT 1 FROM "Data_Car" WHERE "Id"=? LIMIT 1', (target_car_id,))
    if not cur_dst.fetchone():
        con_src.close()
        con_dst.close()
        raise ValueError(f"Target CarID {target_car_id} not found in MAIN.")

    upgrade_table = _pick_upgrade_table(cur_dst, subsystem)
    if not upgrade_table:
        con_src.close()
        con_dst.close()
        raise ValueError(f"No upgrade table found in MAIN for subsystem {subsystem}.")

    # Make sure donor table exists in donor source
    if not _table_exists(cur_src, upgrade_table):
        con_src.close()
        con_dst.close()
        raise ValueError(f'Donor source "{donor_source_db.name}" does not contain table "{upgrade_table}".')

    src_row = _find_level_row(cur_src, upgrade_table, donor_car_id, level)
    if not src_row:
        con_src.close()
        con_dst.close()
        raise ValueError(f"No donor row found for {upgrade_table} Ordinal={donor_car_id} Level={level}.")

    # Special case: Engine uses List_UpgradesEngine and references Data_Engine but no physics cloning required.
    # We still copy the level row and let existing stock engine assignment feature work.
    # For other subsystems, we attempt to clone linked PhysicsIDs if they are base-block.
    rewrites = _clone_physics_ids_from_upgrade_row(cur_src, cur_dst, src_row, donor_car_id, target_car_id, notes)

    # Write the upgrade row (overwriting target)
    n = _write_level_row(cur_dst, upgrade_table, target_car_id, src_row, desired_level=level)
    rows_written[upgrade_table] = rows_written.get(upgrade_table, 0) + n

    # Apply rewrites to the just-written row (if any)
    if rewrites:
        cols_d = _cols(_table_info(cur_dst, upgrade_table))
        level_col = "Level" if "Level" in cols_d else ("level" if "level" in cols_d else None)

        sets = []
        vals: List[Any] = []
        for c, v in rewrites.items():
            if c in cols_d:
                sets.append(f'"{c}"=?')
                vals.append(v)

        if sets:
            if level_col:
                vals.extend([target_car_id, level])
                cur_dst.execute(
                    f'UPDATE "{upgrade_table}" SET {", ".join(sets)} WHERE "Ordinal"=? AND "{level_col}"=?',
                    vals,
                )
            else:
                vals.append(target_car_id)
                cur_dst.execute(
                    f'UPDATE "{upgrade_table}" SET {", ".join(sets)} WHERE "Ordinal"=?',
                    vals,
                )
            rows_written[f"{upgrade_table} (rewrites)"] = cur_dst.rowcount

    con_dst.commit()
    con_src.close()
    con_dst.close()

    return ApplyReport(
        target_car_id=target_car_id,
        donor_car_id=donor_car_id,
        donor_source=donor_source_db,
        subsystem=subsystem,
        level=level,
        rows_written=dict(sorted(rows_written.items(), key=lambda kv: (-kv[1], kv[0]))),
        notes=notes,
    )


# -----------------------------
# Spicy camber (stock suspension row)
# -----------------------------

def apply_spicy_camber(
    main_db: Path,
    target_car_id: int,
    front_camber: float = -2.5,
    rear_camber: float = -4.0,
) -> Dict[str, int]:
    """
    Applies camber by editing List_SpringDamperPhysics.StaticCamber
    for the target car's STOCK spring/damper row (IsStock=1, Level=0).
    """
    con = _connect(main_db)
    cur = con.cursor()
    tables = set(_list_tables(cur))

    if "List_UpgradeSpringDamper" not in tables:
        con.close()
        raise ValueError("MAIN missing List_UpgradeSpringDamper.")
    if "List_SpringDamperPhysics" not in tables:
        con.close()
        raise ValueError("MAIN missing List_SpringDamperPhysics.")

    cols_u = _cols(_table_info(cur, "List_UpgradeSpringDamper"))
    needed = ["Ordinal", "IsStock", "Level"]
    for c in needed:
        if c not in cols_u:
            con.close()
            raise ValueError(f'List_UpgradeSpringDamper missing "{c}".')

    front_col = next((c for c in cols_u if c.lower() == "frontspringdamperphysicsid"), None)
    rear_col = next((c for c in cols_u if c.lower() == "rearspringdamperphysicsid"), None)
    if not front_col or not rear_col:
        con.close()
        raise ValueError("List_UpgradeSpringDamper missing Front/RearSpringDamperPhysicsID columns.")

    cur.execute(
        'SELECT * FROM "List_UpgradeSpringDamper" WHERE "Ordinal"=? AND "IsStock"=1 AND "Level"=0 LIMIT 1',
        (target_car_id,),
    )
    r = cur.fetchone()
    if not r:
        con.close()
        raise ValueError(f"No stock spring/damper row found for CarID {target_car_id} (IsStock=1 Level=0).")

    f_id = _safe_int(r[front_col])
    b_id = _safe_int(r[rear_col])
    if f_id is None or b_id is None:
        con.close()
        raise ValueError("Front/RearSpringDamperPhysicsID values are null/invalid.")

    cols_p = _cols(_table_info(cur, "List_SpringDamperPhysics"))
    pk = _pk_col(_table_info(cur, "List_SpringDamperPhysics"))
    if not pk:
        con.close()
        raise ValueError("List_SpringDamperPhysics has no primary key.")

    cam_col = next((c for c in cols_p if c.lower() == "staticcamber"), None)
    if not cam_col:
        con.close()
        raise ValueError("List_SpringDamperPhysics missing StaticCamber column.")

    out = {"front": 0, "rear": 0}

    cur.execute(f'UPDATE "List_SpringDamperPhysics" SET "{cam_col}"=? WHERE "{pk}"=?', (float(front_camber), f_id))
    out["front"] = cur.rowcount
    cur.execute(f'UPDATE "List_SpringDamperPhysics" SET "{cam_col}"=? WHERE "{pk}"=?', (float(rear_camber), b_id))
    out["rear"] = cur.rowcount

    con.commit()
    con.close()
    return out
