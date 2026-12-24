from datetime import datetime, timedelta

import pytest

from conftest import make_image
from snaptray.library import Library


def test_db_location_respects_env(library, data_dir):
    assert library.db_path == data_dir / "library.db"
    assert library.db_path.exists()


def test_crud(library):
    cid = library.add_capture(make_image(), title="Login page", source="region")
    r = library.get(cid)
    assert r["title"] == "Login page" and r["width"] == 200 and r["height"] == 120
    assert library.load_image(cid).width() == 200
    assert library.load_thumbnail(cid).width() <= 240
    library.rename(cid, "Renamed")
    assert library.get(cid)["title"] == "Renamed"
    library.update_capture(cid, image=make_image(300, 100))
    assert library.get(cid)["width"] == 300
    library.delete([cid])
    assert not library.exists(cid)
    assert library.count() == 0


def test_date_filters(library):
    now = datetime(2026, 12, 12, 16, 0, 0)
    a = library.add_capture(make_image(), created_at=now - timedelta(hours=2))
    b = library.add_capture(make_image(), created_at=now - timedelta(days=3))
    c = library.add_capture(make_image(), created_at=datetime(2026, 10, 5, 9))
    d = library.add_capture(make_image(), created_at=datetime(2025, 3, 1, 9))
    ids = lambda rows: {r["id"] for r in rows}
    assert ids(library.query("today", now=now)) == {a}
    assert ids(library.query("last7", now=now)) == {a, b}
    assert ids(library.query((2026, 10), now=now)) == {c}
    assert ids(library.query((2025,), now=now)) == {d}
    assert ids(library.query("all")) == {a, b, c, d}
    counts = library.date_counts(now=now)
    assert counts["all"] == 4 and counts["today"] == 1 and counts["last7"] == 2
    assert counts["years"][2026]["count"] == 3
    assert counts["years"][2026]["months"] == {12: 2, 10: 1}
    # newest first
    assert [r["id"] for r in library.query()] == [a, b, c, d]


def test_folders(library):
    f1 = library.create_folder("Bug Reports")
    f2 = library.create_folder("Tutorials")
    a = library.add_capture(make_image(), folder_id=f1)
    b = library.add_capture(make_image())
    assert {f["name"]: f["count"] for f in library.folders()} == {"Bug Reports": 1, "Tutorials": 0}
    library.set_folder([b], f2)
    assert [r["id"] for r in library.query(folder=f2)] == [b]
    library.rename_folder(f2, "How-To")
    assert library.get(b)["folder"] == "How-To"
    library.delete_folder(f1)
    assert library.get(a)["folder_id"] is None
    assert library.exists(a)
    assert [r["id"] for r in library.query(folder="unfiled")] == [a]
    with pytest.raises(ValueError):
        library.create_folder("  ")


def test_tags(library):
    a = library.add_capture(make_image(), tags=["ui", "bug"])
    b = library.add_capture(make_image())
    assert library.tags_for(a) == ["bug", "ui"]
    library.add_tags([a, b], ["docs"])
    assert {t["name"]: t["count"] for t in library.tags()} == {"bug": 1, "docs": 2, "ui": 1}
    assert {r["id"] for r in library.query(tag="docs")} == {a, b}
    assert {r["id"] for r in library.query(tag="DOCS")} == {a, b}
    library.remove_tags([a], ["ui"])
    assert library.tags_for(a) == ["bug", "docs"]
    library.set_tags(b, ["x", "y"])
    assert library.tags_for(b) == ["x", "y"]
    library.delete_tag("x")
    assert library.tags_for(b) == ["y"]


def test_search(library):
    f = library.create_folder("Invoices")
    a = library.add_capture(make_image(), title="Checkout error", tags=["payment"],
                            created_at=datetime(2026, 11, 3, 10))
    b = library.add_capture(make_image(), title="Dashboard", folder_id=f,
                            created_at=datetime(2026, 12, 1, 10))
    ids = lambda s: {r["id"] for r in library.query(search=s)}
    assert ids("checkout") == {a}
    assert ids("payment") == {a}
    assert ids("invoices") == {b}
    assert ids("2026-12") == {b}
    assert ids("november") == {a}
    assert ids("checkout payment") == {a}
    assert ids("nothing-here") == set()


def test_editable_layers_persist(library, qapp):
    from snaptray.canvas import CanvasScene
    sc = CanvasScene(make_image())
    sc.add_annotation("arrow", 10, 10, p1=[0, 0], p2=[50, 40])
    sc.add_annotation("callout", 60, 20)
    cid = library.add_capture(sc.base_image, elements=sc.elements())
    lib2 = Library(library.root)
    rec = lib2.get(cid)
    assert [e["kind"] for e in rec["elements"]] == ["arrow", "callout"]
    sc2 = CanvasScene(lib2.load_image(cid))
    sc2.load_elements(rec["elements"])
    assert len(sc2.annotation_items()) == 2
    arrow = [i for i in sc2.annotation_items() if i.kind == "arrow"][0]
    sc2.move_items([arrow], 5, 5)       # still movable after reopening
    assert arrow.pos().x() == 15
    lib2.close()
