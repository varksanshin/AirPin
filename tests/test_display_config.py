"""V0.4.3: exact topology control. Reproduces the user's PC (2026-12-04):
a new Parsec monitor cloned by Windows onto the glasses' source, reported via
the Intel adapter, while its free paths go through the Parsec adapter with
another target id."""
import ctypes
import unittest

from airpin import display_config as dc

INTEL, PARSEC = (99090, 0), (168985, 0)
INVALID = dc.MODE_IDX_INVALID


def path(src_adapter, src_id, tgt_adapter, tgt_id, active=True, available=True, smode=0, tmode=0):
    p = dc.PATH_INFO()
    p.sourceInfo.adapterId.LowPart, p.sourceInfo.adapterId.HighPart = src_adapter
    p.sourceInfo.id, p.sourceInfo.modeInfoIdx = src_id, smode
    p.targetInfo.adapterId.LowPart, p.targetInfo.adapterId.HighPart = tgt_adapter
    p.targetInfo.id, p.targetInfo.modeInfoIdx = tgt_id, tmode
    p.targetInfo.targetAvailable = available
    p.flags = dc.DISPLAYCONFIG_PATH_ACTIVE if active else 0
    return p


# monitor identity by (adapter, target id), as the device path would give it
NAMES = {(INTEL, 8388688): "cmn1521", (INTEL, 20547): "tcl03d4",
         (INTEL, 100663552): "psccdd0", (PARSEC, 256): "psccdd0"}


def ident(p):
    return NAMES[dc._tgt(p)]


def all_paths():
    out = []
    for tgt in (8388688, 20547):                       # laptop panel, glasses: Intel sources 0..2
        for s in range(3):
            out.append(path(INTEL, s, INTEL, tgt, active=False, smode=INVALID, tmode=INVALID))
    out.append(path(INTEL, 1, INTEL, 100663552, active=False, smode=INVALID, tmode=INVALID))
    for s in range(1, 4):                              # Parsec monitor via its own adapter
        out.append(path(PARSEC, s, PARSEC, 256, active=False, smode=INVALID, tmode=INVALID))
    return out


class PlanSplit(unittest.TestCase):
    def test_parsec_cloned_on_glasses_is_split_through_its_own_adapter(self):
        active = [path(INTEL, 0, INTEL, 8388688, smode=1, tmode=0),
                  path(INTEL, 1, INTEL, 20547, smode=3, tmode=2),
                  path(INTEL, 1, INTEL, 100663552, smode=3, tmode=4)]     # clone
        self.assertEqual(len(dc.clone_groups(active)), 1)
        paths, changed = dc.plan_split(active, all_paths(), ident)
        self.assertEqual(changed, 1)
        self.assertEqual(len(paths), 3)
        self.assertEqual(dc.clone_groups(paths), {})
        # primary and glasses keep source AND modes (position unchanged)
        self.assertEqual((paths[0].sourceInfo.id, paths[0].sourceInfo.modeInfoIdx), (0, 1))
        self.assertEqual((paths[1].sourceInfo.id, paths[1].sourceInfo.modeInfoIdx), (1, 3))
        new = paths[2]
        self.assertEqual(dc._src(new), (PARSEC, 1))
        self.assertEqual(new.sourceInfo.modeInfoIdx, INVALID)
        self.assertEqual(new.targetInfo.modeInfoIdx, INVALID)
        self.assertEqual(new.flags, dc.DISPLAYCONFIG_PATH_ACTIVE)

    def test_glasses_duplicating_the_pc(self):
        # the user's launch state today: Win+P Duplicate (laptop + glasses on DISPLAY1)
        active = [path(INTEL, 0, INTEL, 20547, smode=1, tmode=0),
                  path(INTEL, 0, INTEL, 8388688, smode=1, tmode=2)]
        paths, changed = dc.plan_split(active, all_paths(), ident)
        self.assertEqual(changed, 1)
        self.assertEqual(dc.clone_groups(paths), {})
        self.assertEqual(dc._src(paths[0]), (INTEL, 0))          # first keeps the primary source
        self.assertNotEqual(dc._src(paths[1]), (INTEL, 0))

    def test_extended_topology_is_left_untouched(self):
        active = [path(INTEL, 0, INTEL, 8388688), path(INTEL, 1, INTEL, 20547)]
        paths, changed = dc.plan_split(active, [p for p in all_paths() if ident(p) != "psccdd0"], ident)
        self.assertEqual(changed, 0)
        self.assertEqual(len(paths), 2)

    def test_monitor_disabled_by_user_stays_disabled(self):
        active = [path(INTEL, 0, INTEL, 8388688), path(INTEL, 1, INTEL, 20547)]
        paths, changed = dc.plan_split(active, all_paths(), ident)   # Parsec connected, inactive
        self.assertEqual(changed, 0)
        self.assertEqual(len(paths), 2)

    def test_clone_member_never_moved_to_unavailable_path(self):
        active = [path(INTEL, 0, INTEL, 8388688), path(INTEL, 0, INTEL, 20547)]
        others = [path(INTEL, 1, INTEL, 20547, active=False, available=False)]
        paths, changed = dc.plan_split(active, others, ident)
        self.assertEqual(changed, 0)

    def test_no_free_source_leaves_clone(self):
        active = [path(INTEL, 0, INTEL, 8388688), path(INTEL, 0, INTEL, 20547)]
        only_used = [path(INTEL, 0, INTEL, 20547, active=False)]
        paths, changed = dc.plan_split(active, only_used, ident)
        self.assertEqual(changed, 0)                   # nothing invented


class SnapshotJson(unittest.TestCase):
    def test_roundtrip_bytes(self):
        m = dc.MODE_INFO()
        m.infoType, m.u.source.width, m.u.source.x = dc.MODE_SOURCE, 1920, -1920
        snap = dc.Snapshot([path(INTEL, 1, INTEL, 20547, smode=0)], [m])
        back = dc.Snapshot.from_json(snap.to_json())
        self.assertEqual(bytes(back.paths[0]), bytes(snap.paths[0]))
        self.assertEqual(back.modes[0].u.source.x, -1920)

    def test_struct_sizes_match_windows(self):
        self.assertEqual(ctypes.sizeof(dc.PATH_INFO), 72)
        self.assertEqual(ctypes.sizeof(dc.MODE_INFO), 64)


if __name__ == "__main__":
    unittest.main()
