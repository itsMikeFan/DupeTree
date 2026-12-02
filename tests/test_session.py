import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dupetree.engine.common import FileInfo, Group
from dupetree.session import Session, drive


def _g(kind, risk=None, n=3, size=100):
    g = Group("a.bin", kind, [FileInfo(rf"{'CDE'[i % 3]}:\x\a{i}.bin", size, 1000 + i) for i in range(n)])
    g.risk = risk
    return g


def test_drive():
    assert drive(r"c:\x") == "C:" and drive(r"\\srv\share\x") == r"\\srv\share" and drive("/x") == "/"


def test_keeper_never_checked_and_rules():
    s = Session()
    g = _g("identic")
    s.set_results([g], {}, [], "name")
    oldest = g.files[0]
    assert s.is_keeper(g, oldest)
    assert not s.toggle(g, oldest)            # keeper cannot go in the basket
    assert s.toggle(g, g.files[1]) and s.is_checked(g.files[1])
    s.set_keeper(g, g.files[1])               # making a checked file the keeper unchecks it
    assert not s.is_checked(g.files[1])
    s.apply_keep_rule("newest")
    assert s.is_keeper(g, g.files[-1])
    s.apply_keep_rule("oldest", "D:")
    assert s.is_keeper(g, g.files[1])


def test_locked_and_smart_select():
    s = Session()
    safe, risky, unverified, diff = _g("identic"), _g("identic", "game"), _g("egal"), _g("diferit")
    s.set_results([safe, risky, unverified, diff], {}, [], "name")
    assert s.smart_select(s.groups) == 2       # only the safe identical group
    assert not s.toggle(risky, risky.files[1])  # locked
    s.unlock(risky)
    assert s.toggle(risky, risky.files[1])
    assert s.smart_select(s.groups, include_likely=True) == 3   # unlocked risky copy + name+size group, never "diferit"
    _, warn = s.review()
    assert risky in warn["risky"] and unverified in warn["unverified"]
    assert not warn["no_copy"] and diff not in warn["different"]


def test_remove_and_restore_files():
    s = Session()
    g = _g("identic", n=2)
    s.set_results([g], {}, [], "name")
    gone = g.files[1]
    s.toggle(g, gone)
    s.remove_files([(gone, g)])
    assert s.groups == [] and not s.checked
    s.restore_files([(gone, g)])
    assert s.groups == [g] and len(g.files) == 2


def test_filters():
    s = Session()
    a, b = _g("identic", size=50 * 2**20), _g("diferit", "app")
    s.set_results([a, b], {}, [], "name")
    s.filters["hide_risky"] = True
    assert s.visible_groups() == [a]
    s.filters["hide_risky"] = False
    s.filters["kinds"] = {"diferit"}
    assert s.visible_groups() == [b]


def test_space_items_need_confirmation():
    s = Session()
    assert s.add_space_item(r"D:\Old\movies", 20 * 1024 ** 3, 0, None, 12)
    assert not s.add_space_item(r"D:\Old\movies", 1, 0)          # already in the basket
    s.add_space_item(r"C:\Games\x.pak", 10, 0, "game")
    _items, warn = s.review()
    assert not warn["no_copy"] and len(warn["space"]) == 2
    assert [g.title for g in warn["big"]] == ["movies"] and [g.title for g in warn["risky"]] == ["x.pak"]
