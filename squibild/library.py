"""Persistent capture library: SQLite + real files mirrored in ~/Pictures/Squibild.

Default location: ~/Pictures/Squibild (override with SQUIBILD_DATA_DIR).
Each capture is stored as a real PNG in ~/Pictures/Squibild (or its mirrored
subfolder), with SQLite tracking metadata, editable annotation layers (JSON),
folders/subfolders, and tags.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from .qt import Qt
from .qt import QImage

from .config import data_dir

THUMB = 240
FMT = "%Y-%m-%d %H:%M:%S"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES folders(id) ON DELETE CASCADE,
    rel_path TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS captures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    image_path TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    width INTEGER, height INTEGER,
    elements_json TEXT NOT NULL DEFAULT '[]',
    folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL,
    source TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS capture_tags (
    capture_id INTEGER NOT NULL REFERENCES captures(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (capture_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_captures_created ON captures(created_at);
"""


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _safe_name(name: str, fallback: str = "capture") -> str:
    cleaned = "".join(c if c.isalnum() or c in " -_." else "_" for c in name).strip(" .")
    return cleaned or fallback


def _unique_path(directory: Path, stem: str, ext: str = ".png") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    cand = directory / f"{stem}{ext}"
    n = 2
    while cand.exists():
        cand = directory / f"{stem}-{n}{ext}"
        n += 1
    return cand


def make_thumbnail(img: QImage) -> QImage:
    return img.scaled(THUMB, THUMB, Qt.AspectRatioMode.KeepAspectRatio,
                      Qt.TransformationMode.SmoothTransformation)


class Library:
    def __init__(self, root: str | Path | None = None, auto_sync: bool = True):
        self.root = Path(root) if root else data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir = self.root / ".thumbs"
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "library.db"
        self.db = sqlite3.connect(str(self.db_path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self._migrate_folders_table()
        self.db.commit()
        if auto_sync:
            self.sync_from_disk()

    def _migrate_folders_table(self):
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(folders)").fetchall()}
        if "parent_id" not in cols:
            self.db.execute("ALTER TABLE folders ADD COLUMN parent_id INTEGER REFERENCES folders(id) ON DELETE CASCADE")
        if "rel_path" not in cols:
            self.db.execute("ALTER TABLE folders ADD COLUMN rel_path TEXT")
            for r in self.db.execute("SELECT id, name FROM folders").fetchall():
                self.db.execute("UPDATE folders SET rel_path = ? WHERE id = ?", (_safe_name(r["name"], "folder"), r["id"]))

    def close(self):
        self.db.close()

    # ------------------------------------------------------------ disk sync
    def _folder_dir(self, folder_id: int | None) -> Path:
        if folder_id is None:
            return self.root
        r = self.db.execute("SELECT rel_path FROM folders WHERE id = ?", (folder_id,)).fetchone()
        if r is None:
            return self.root
        p = self.root / r["rel_path"]
        p.mkdir(parents=True, exist_ok=True)
        return p

    def sync_from_disk(self) -> int:
        """Discover existing subfolders and images under self.root and register them."""
        added = 0
        known_paths = {
            str(Path(r["image_path"]).resolve())
            for r in self.db.execute("SELECT image_path FROM captures").fetchall()
        }
        known_folders = {
            r["rel_path"]: r["id"]
            for r in self.db.execute("SELECT id, rel_path FROM folders").fetchall()
        }

        def ensure_folder(rel: Path) -> int | None:
            if str(rel) in ("", "."):
                return None
            key = rel.as_posix()
            if key in known_folders:
                return known_folders[key]
            parent_id = ensure_folder(rel.parent)
            cur = self.db.execute(
                "INSERT INTO folders(name, parent_id, rel_path, created_at) VALUES (?,?,?,?)",
                (rel.name, parent_id, key, _now().strftime(FMT)),
            )
            fid = cur.lastrowid
            known_folders[key] = fid
            return fid

        for dirpath, dirnames, filenames in os.walk(self.root):
            # Skip hidden directories (.thumbs, .git, etc.)
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            dp = Path(dirpath)
            rel_dir = dp.relative_to(self.root)
            fid = ensure_folder(rel_dir)
            for fn in sorted(filenames):
                if fn.startswith("."):
                    continue
                fp = dp / fn
                if fp.suffix.lower() not in IMAGE_EXTS:
                    continue
                res = str(fp.resolve())
                if res in known_paths:
                    continue
                img = QImage(str(fp))
                if img.isNull():
                    continue
                mtime = datetime.fromtimestamp(fp.stat().st_mtime).replace(microsecond=0)
                tkey = uuid.uuid4().hex
                thumb_path = self.thumbs_dir / f"{tkey}.png"
                make_thumbnail(img).save(str(thumb_path), "PNG")
                self.db.execute(
                    "INSERT INTO captures(title, created_at, updated_at, image_path, thumb_path, width, height,"
                    " elements_json, folder_id, source) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (fp.stem, mtime.strftime(FMT), _now().strftime(FMT), str(fp), str(thumb_path),
                     img.width(), img.height(), "[]", fid, "disk"),
                )
                known_paths.add(res)
                added += 1
        self.db.commit()
        return added

    # ------------------------------------------------------------ captures
    def add_capture(self, image: QImage, title: str | None = None, elements: list | None = None,
                    folder_id: int | None = None, tags=(), created_at: datetime | None = None,
                    source: str = "", thumbnail: QImage | None = None) -> int:
        created = (created_at or _now()).replace(microsecond=0)
        title = title or f"Capture {created.strftime('%Y-%m-%d %H-%M-%S')}"
        target_dir = self._folder_dir(folder_id)
        img_path = _unique_path(target_dir, _safe_name(title), ".png")
        thumb_path = self.thumbs_dir / f"{uuid.uuid4().hex}.png"
        if not image.save(str(img_path), "PNG"):
            raise IOError(f"could not write {img_path}")
        make_thumbnail(thumbnail if thumbnail is not None else image).save(str(thumb_path), "PNG")
        cur = self.db.execute(
            "INSERT INTO captures(title, created_at, updated_at, image_path, thumb_path, width, height,"
            " elements_json, folder_id, source) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (title, created.strftime(FMT), _now().strftime(FMT), str(img_path), str(thumb_path),
             image.width(), image.height(), json.dumps(elements or []), folder_id, source))
        cid = cur.lastrowid
        self.db.commit()
        if tags:
            self.add_tags([cid], tags)
        return cid

    def update_capture(self, cid: int, image: QImage | None = None, elements: list | None = None,
                       thumbnail: QImage | None = None, title: str | None = None) -> None:
        row = self._row(cid)
        sets, args = ["updated_at = ?"], [_now().strftime(FMT)]
        img_path = Path(row["image_path"])
        if title is not None and title != row["title"]:
            sets.append("title = ?")
            args.append(title)
            if img_path.exists():
                new_path = _unique_path(img_path.parent, _safe_name(title), img_path.suffix or ".png")
                shutil.move(str(img_path), str(new_path))
                img_path = new_path
                sets.append("image_path = ?")
                args.append(str(img_path))
        if image is not None:
            img_path.parent.mkdir(parents=True, exist_ok=True)
            image.save(str(img_path), "PNG")
            sets += ["width = ?", "height = ?"]
            args += [image.width(), image.height()]
        if image is not None or thumbnail is not None:
            src = thumbnail if thumbnail is not None else image
            make_thumbnail(src).save(row["thumb_path"], "PNG")
        if elements is not None:
            sets.append("elements_json = ?")
            args.append(json.dumps(elements))
        self.db.execute(f"UPDATE captures SET {', '.join(sets)} WHERE id = ?", (*args, cid))
        self.db.commit()

    def update_capture_metadata(self, cid: int, *, width: int, height: int,
                                elements: list | None = None) -> tuple[str, str]:
        """F5: Fast SQLite metadata update on the GUI thread; returns (image_path, thumb_path) for async disk write."""
        row = self._row(cid)
        sets = ["updated_at = ?", "width = ?", "height = ?"]
        args: list = [_now().strftime(FMT), int(width), int(height)]
        if elements is not None:
            sets.append("elements_json = ?")
            args.append(json.dumps(elements))
        self.db.execute(f"UPDATE captures SET {', '.join(sets)} WHERE id = ?", (*args, cid))
        self.db.commit()
        return str(row["image_path"]), str(row["thumb_path"])

    @staticmethod
    def write_capture_files(img_path: str, thumb_path: str,
                            image: QImage | None = None, thumbnail: QImage | None = None) -> None:
        """F5: Write capture image and thumbnail PNGs to disk (safe to run off the GUI thread)."""
        if image is not None:
            p = Path(img_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".png.tmp")
            image.save(str(tmp), "PNG")
            tmp.replace(p)
        if image is not None or thumbnail is not None:
            src = thumbnail if thumbnail is not None else image
            tp = Path(thumb_path)
            tp.parent.mkdir(parents=True, exist_ok=True)
            ttmp = tp.with_suffix(".png.tmp")
            make_thumbnail(src).save(str(ttmp), "PNG")
            ttmp.replace(tp)

    def rename(self, cid: int, title: str):
        self.update_capture(cid, title=title)

    def _row(self, cid: int) -> sqlite3.Row:
        row = self.db.execute("SELECT * FROM captures WHERE id = ?", (cid,)).fetchone()
        if row is None:
            raise KeyError(cid)
        return row

    def _decorate(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        d["tags"] = self.tags_for(d["id"])
        d["elements"] = json.loads(d.pop("elements_json") or "[]")
        d["folder"] = None
        if d["folder_id"] is not None:
            f = self.db.execute("SELECT name FROM folders WHERE id = ?", (d["folder_id"],)).fetchone()
            d["folder"] = f["name"] if f else None
        d["created"] = datetime.strptime(d["created_at"], FMT)
        return d

    def get(self, cid: int) -> dict:
        return self._decorate(self._row(cid))

    def exists(self, cid: int) -> bool:
        return self.db.execute("SELECT 1 FROM captures WHERE id = ?", (cid,)).fetchone() is not None

    def load_image(self, cid: int) -> QImage:
        return QImage(self._row(cid)["image_path"])

    def load_thumbnail(self, cid: int) -> QImage:
        return QImage(self._row(cid)["thumb_path"])

    def delete(self, ids) -> None:
        for cid in ids:
            try:
                row = self._row(cid)
            except KeyError:
                continue
            for p in (row["image_path"], row["thumb_path"]):
                Path(p).unlink(missing_ok=True)
            self.history_path(cid).unlink(missing_ok=True)
            self.db.execute("DELETE FROM captures WHERE id = ?", (cid,))
        self.db.commit()

    def history_path(self, cid: int) -> Path:
        d = self.root / "history"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{int(cid)}.json"

    def save_history(self, cid: int, snapshots: list[dict], index: int,
                     max_steps: int = 15, max_bytes: int = 25 * 1024 * 1024) -> None:
        """#10: Persist per-image undo history beside library metadata with step and byte caps."""
        if not snapshots or len(snapshots) < 2:
            self.history_path(cid).unlink(missing_ok=True)
            return
        import base64
        from .qt import QBuffer, QByteArray, QIODevice
        # Keep the most recent max_steps + 1 snapshots around current index
        if len(snapshots) > max_steps + 1:
            trim = len(snapshots) - (max_steps + 1)
            snapshots = snapshots[trim:]
            index = max(0, index - trim)
        encoded = []
        total_bytes = 0
        for snap in snapshots:
            img = snap["image"]
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            b64 = base64.b64encode(bytes(ba)).decode("ascii")
            entry = {"image_b64": b64, "items": snap.get("items", []), "step": int(snap.get("step", 1))}
            encoded.append(entry)
            total_bytes += len(b64)
        # Trim oldest entries if total serialized size exceeds max_bytes
        while len(encoded) > 2 and total_bytes > max_bytes:
            removed = encoded.pop(0)
            total_bytes -= len(removed["image_b64"])
            index = max(0, index - 1)
        payload = {"index": max(0, min(len(encoded) - 1, int(index))), "snapshots": encoded}
        p = self.history_path(cid)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(p)

    def load_history(self, cid: int) -> tuple[list[dict], int] | None:
        """#10: Load persisted per-image undo history, or None if unavailable."""
        p = self.history_path(cid)
        if not p.exists():
            return None
        import base64
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            snaps = []
            for entry in raw.get("snapshots", []):
                data = base64.b64decode(entry["image_b64"])
                img = QImage()
                if not img.loadFromData(data, "PNG") or img.isNull():
                    return None
                snaps.append({
                    "image": img.convertToFormat(QImage.Format.Format_ARGB32),
                    "items": list(entry.get("items", [])),
                    "step": int(entry.get("step", 1)),
                })
            if len(snaps) < 2:
                return None
            idx = max(0, min(len(snaps) - 1, int(raw.get("index", len(snaps) - 1))))
            return snaps, idx
        except Exception:
            return None

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM captures").fetchone()[0]

    # ------------------------------------------------------------ queries
    @staticmethod
    def date_bounds(date_filter, now: datetime | None = None):
        now = now or _now()
        if date_filter in (None, "all"):
            return None
        if date_filter == "today":
            start = now.replace(hour=0, minute=0, second=0)
            return start, start + timedelta(days=1)
        if date_filter == "last7":
            start = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0)
            return start, now.replace(hour=23, minute=59, second=59) + timedelta(seconds=1)
        if isinstance(date_filter, (tuple, list)):
            if len(date_filter) == 1:
                y = int(date_filter[0])
                return datetime(y, 1, 1), datetime(y + 1, 1, 1)
            y, m = int(date_filter[0]), int(date_filter[1])
            end = datetime(y + 1, 1, 1) if m == 12 else datetime(y, m + 1, 1)
            return datetime(y, m, 1), end
        raise ValueError(date_filter)

    def _descendant_folder_ids(self, fid: int) -> list[int]:
        """Return fid plus all nested subfolder ids under it."""
        result = [int(fid)]
        queue = [int(fid)]
        while queue:
            cur = queue.pop(0)
            children = [r["id"] for r in self.db.execute("SELECT id FROM folders WHERE parent_id = ?", (cur,)).fetchall()]
            result.extend(children)
            queue.extend(children)
        return result

    def query(self, date=None, folder=None, tag: str | None = None, search: str | None = None,
              now: datetime | None = None, limit: int | None = None) -> list[dict]:
        """folder: None = any, 'unfiled' = no folder, int = folder id (includes subfolders)."""
        sql, args = "SELECT c.* FROM captures c", []
        where = []
        if tag:
            sql += " JOIN capture_tags ct ON ct.capture_id = c.id JOIN tags t ON t.id = ct.tag_id"
            where.append("t.name = ? COLLATE NOCASE")
            args.append(tag)
        b = self.date_bounds(date, now)
        if b:
            where.append("c.created_at >= ? AND c.created_at < ?")
            args += [b[0].strftime(FMT), b[1].strftime(FMT)]
        if folder == "unfiled":
            where.append("c.folder_id IS NULL")
        elif folder is not None:
            fids = self._descendant_folder_ids(int(folder))
            ph = ",".join("?" for _ in fids)
            where.append(f"c.folder_id IN ({ph})")
            args.extend(fids)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY c.created_at DESC, c.id DESC"
        rows = [self._decorate(r) for r in self.db.execute(sql, args).fetchall()]
        if search:
            terms = search.lower().split()
            out = []
            for d in rows:
                hay = " ".join([d["title"], d["folder"] or "", " ".join(d["tags"]), d["created_at"],
                                d["created"].strftime("%B %b %A %Y"), d.get("source") or ""]).lower()
                if all(t in hay for t in terms):
                    out.append(d)
            rows = out
        return rows[:limit] if limit else rows

    def recent(self, n: int = 30) -> list[dict]:
        return self.query(limit=n)

    def date_counts(self, now: datetime | None = None) -> dict:
        """{'all': n, 'today': n, 'last7': n, 'years': {y: {'count': n, 'months': {m: n}}}}"""
        out = {"all": self.count(), "today": len(self.query("today", now=now)),
               "last7": len(self.query("last7", now=now)), "years": {}}
        for r in self.db.execute("SELECT substr(created_at,1,4) y, substr(created_at,6,2) m, COUNT(*) n "
                                 "FROM captures GROUP BY y, m ORDER BY y DESC, m DESC"):
            y = out["years"].setdefault(int(r["y"]), {"count": 0, "months": {}})
            y["months"][int(r["m"])] = r["n"]
            y["count"] += r["n"]
        return out

    # ------------------------------------------------------------ folders (mirrored on disk)
    def create_folder(self, name: str, parent_id: int | None = None) -> int:
        name = name.strip()
        if not name:
            raise ValueError("folder name required")
        safe = _safe_name(name, "folder")
        if parent_id is not None:
            pr = self.db.execute("SELECT rel_path FROM folders WHERE id = ?", (parent_id,)).fetchone()
            if pr is None:
                raise KeyError(parent_id)
            rel = f"{pr['rel_path']}/{safe}"
        else:
            rel = safe
        disk_dir = self.root / rel
        disk_dir.mkdir(parents=True, exist_ok=True)
        cur = self.db.execute(
            "INSERT INTO folders(name, parent_id, rel_path, created_at) VALUES (?, ?, ?, ?)",
            (name, parent_id, rel, _now().strftime(FMT)),
        )
        self.db.commit()
        return cur.lastrowid

    def rename_folder(self, fid: int, name: str):
        name = name.strip()
        if not name:
            raise ValueError("folder name required")
        row = self.db.execute("SELECT * FROM folders WHERE id = ?", (fid,)).fetchone()
        if row is None:
            raise KeyError(fid)
        old_rel = row["rel_path"]
        safe = _safe_name(name, "folder")
        parent_rel = Path(old_rel).parent
        new_rel = safe if str(parent_rel) in ("", ".") else f"{parent_rel.as_posix()}/{safe}"
        old_dir = self.root / old_rel
        new_dir = self.root / new_rel
        if old_dir.exists() and old_dir != new_dir:
            new_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old_dir), str(new_dir))
        else:
            new_dir.mkdir(parents=True, exist_ok=True)
        self.db.execute("UPDATE folders SET name = ?, rel_path = ? WHERE id = ?", (name, new_rel, fid))
        # Update descendant folder rel_paths and capture image_paths
        for sub in self.db.execute("SELECT id, rel_path FROM folders WHERE rel_path LIKE ?", (f"{old_rel}/%",)).fetchall():
            updated_sub = new_rel + sub["rel_path"][len(old_rel):]
            self.db.execute("UPDATE folders SET rel_path = ? WHERE id = ?", (updated_sub, sub["id"]))
        old_prefix = str(old_dir)
        new_prefix = str(new_dir)
        for cap in self.db.execute("SELECT id, image_path FROM captures").fetchall():
            if cap["image_path"].startswith(old_prefix + os.sep):
                new_p = new_prefix + cap["image_path"][len(old_prefix):]
                self.db.execute("UPDATE captures SET image_path = ? WHERE id = ?", (new_p, cap["id"]))
        self.db.commit()

    def delete_folder(self, fid: int):
        """Move captures inside back to root (unfiled), then delete the mirrored directory."""
        row = self.db.execute("SELECT * FROM folders WHERE id = ?", (fid,)).fetchone()
        if row is None:
            return
        fids = self._descendant_folder_ids(fid)
        ph = ",".join("?" for _ in fids)
        caps = self.db.execute(f"SELECT id, image_path, title FROM captures WHERE folder_id IN ({ph})", fids).fetchall()
        for cap in caps:
            src = Path(cap["image_path"])
            if src.exists():
                dst = _unique_path(self.root, _safe_name(cap["title"]), src.suffix or ".png")
                shutil.move(str(src), str(dst))
                self.db.execute("UPDATE captures SET folder_id = NULL, image_path = ? WHERE id = ?", (str(dst), cap["id"]))
            else:
                self.db.execute("UPDATE captures SET folder_id = NULL WHERE id = ?", (cap["id"],))
        self.db.execute("DELETE FROM folders WHERE id = ?", (fid,))
        self.db.commit()
        disk_dir = self.root / row["rel_path"]
        if disk_dir.exists():
            shutil.rmtree(disk_dir, ignore_errors=True)

    def folders(self) -> list[dict]:
        rows = [dict(r) for r in self.db.execute(
            "SELECT id, name, parent_id, rel_path FROM folders ORDER BY rel_path COLLATE NOCASE"
        ).fetchall()]
        for r in rows:
            fids = self._descendant_folder_ids(r["id"])
            ph = ",".join("?" for _ in fids)
            r["count"] = self.db.execute(f"SELECT COUNT(*) FROM captures WHERE folder_id IN ({ph})", fids).fetchone()[0]
        return rows

    def folder_id(self, name: str) -> int | None:
        r = self.db.execute("SELECT id FROM folders WHERE name = ?", (name,)).fetchone()
        return r["id"] if r else None

    def folder_path(self, fid: int) -> Path:
        return self._folder_dir(fid)

    def unfiled_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM captures WHERE folder_id IS NULL").fetchone()[0]

    def set_folder(self, ids, fid: int | None):
        target_dir = self._folder_dir(fid)
        for cid in ids:
            row = self.db.execute("SELECT image_path, title FROM captures WHERE id = ?", (cid,)).fetchone()
            if row is None:
                continue
            src = Path(row["image_path"])
            new_path = str(src)
            if src.exists() and src.parent.resolve() != target_dir.resolve():
                dst = _unique_path(target_dir, _safe_name(row["title"]), src.suffix or ".png")
                shutil.move(str(src), str(dst))
                new_path = str(dst)
            self.db.execute("UPDATE captures SET folder_id = ?, image_path = ? WHERE id = ?", (fid, new_path, cid))
        self.db.commit()

    # ------------------------------------------------------------ tags
    def create_tag(self, name: str) -> int:
        name = name.strip()
        if not name:
            raise ValueError("tag name required")
        self.db.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
        self.db.commit()
        return self.db.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]

    def delete_tag(self, name: str):
        self.db.execute("DELETE FROM tags WHERE name = ?", (name,))
        self.db.commit()

    def tags(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT t.id, t.name, COUNT(ct.capture_id) AS count FROM tags t "
            "LEFT JOIN capture_tags ct ON ct.tag_id = t.id GROUP BY t.id ORDER BY t.name COLLATE NOCASE")]

    def tags_for(self, cid: int) -> list[str]:
        return [r["name"] for r in self.db.execute(
            "SELECT t.name FROM tags t JOIN capture_tags ct ON ct.tag_id = t.id "
            "WHERE ct.capture_id = ? ORDER BY t.name COLLATE NOCASE", (cid,))]

    def add_tags(self, ids, names):
        for n in [n.strip() for n in names if n and n.strip()]:
            tid = self.create_tag(n)
            self.db.executemany("INSERT OR IGNORE INTO capture_tags(capture_id, tag_id) VALUES (?, ?)",
                                [(i, tid) for i in ids])
        self.db.commit()

    def remove_tags(self, ids, names):
        for n in names:
            r = self.db.execute("SELECT id FROM tags WHERE name = ?", (n.strip(),)).fetchone()
            if r:
                self.db.executemany("DELETE FROM capture_tags WHERE capture_id = ? AND tag_id = ?",
                                    [(i, r["id"]) for i in ids])
        self.db.commit()

    def set_tags(self, cid: int, names):
        self.db.execute("DELETE FROM capture_tags WHERE capture_id = ?", (cid,))
        self.db.commit()
        self.add_tags([cid], names)
