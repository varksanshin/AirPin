"""V0.4.1: side-screen choice and role assignment with the user's real
topologies (glasses mirroring a Parsec screen, extra Parsec output freed
when Windows splits the mirror)."""
import unittest

from airpin.displays import Display
from airpin.workspace import classify, plan_moves, assign_roles

PRIMARY = 0x4


CMN = r"MONITOR\CMN1521\{4d36e96e}"
PSC = r"MONITOR\PSCCDD0\{4d36e96e}"
TCL = r"MONITOR\TCL03D4\{4d36e96e}"


def dev(name):
    return "\\\\.\\" + name          # \\.\DISPLAYn


def d(name, x, ids, flags=0, adapter="Parsec Virtual Display Adapter", w=1920):
    return Display(dev(name), adapter, "m", ids[0], flags, x, 0, w, 1080, 60, monitor_ids=ids)


def pc(x=0):
    return d("DISPLAY1", x, [CMN], flags=PRIMARY, adapter="Intel(R) Graphics")


class ClassifyTest(unittest.TestCase):
    def test_mirror_host_is_not_a_side_screen(self):
        ds = [pc(), d("DISPLAY2", 1920, [PSC, TCL])]
        primary, glasses, parsec = classify(ds)
        self.assertEqual(primary.device, dev("DISPLAY1"))
        self.assertEqual(parsec, [])
        self.assertTrue(ds[1].hosts_glasses)

    def test_extended_glasses(self):
        ds = [pc(), d("DISPLAY2", 1920, [TCL], adapter="Intel(R) Graphics"),
              d("DISPLAY17", 3840, [PSC]), d("DISPLAY18", 5760, [PSC])]
        primary, glasses, parsec = classify(ds)
        self.assertEqual(glasses.device, dev("DISPLAY2"))
        self.assertEqual([p.device for p in parsec], [dev("DISPLAY17"), dev("DISPLAY18")])


class PlanTest(unittest.TestCase):
    def check(self, ds):
        primary, glasses, parsec = classify(ds)
        moves, plan = plan_moves(primary, glasses, parsec)
        for dev, (x, y) in moves.items():          # simulate Windows applying it
            for disp in ds:
                if disp.device == dev:
                    disp.x, disp.y = x, y
        primary, glasses, parsec = classify(ds)
        roles = assign_roles(primary, parsec, plan)
        self.assertEqual(roles["left"].rect[:2], (-1920, 0))
        self.assertEqual(roles["center"].rect[:2], (0, 0))
        self.assertEqual(roles["right"].rect[:2], (1920, 0))
        self.assertEqual((glasses.x, glasses.y), (3840, 0))
        xs = sorted(disp.x for disp in ds)
        self.assertEqual(len(set(xs)), len(xs), "overlapping screens")
        return roles, ds

    def test_two_parsec(self):
        self.check([pc(), d("DISPLAY2", 1920, [TCL], adapter="Intel"),
                    d("DISPLAY17", 3840, [PSC]), d("DISPLAY18", 5760, [PSC])])

    def test_three_free_parsec_regression(self):
        # Real log of the failing run: a 3rd free Parsec output appeared and
        # the right screen ended at x=5760, past the glasses.
        roles, ds = self.check([pc(), d("DISPLAY2", 1920, [TCL], adapter="Intel"),
                                d("DISPLAY17", 3840, [PSC]), d("DISPLAY18", 5760, [PSC]),
                                d("DISPLAY19", 7680, [PSC])])
        parked = [disp for disp in ds if disp not in roles.values() and not disp.hosts_glasses]
        self.assertEqual([p.x for p in parked], [5760])     # right of the glasses

    def test_parsec_left_of_primary(self):
        self.check([pc(), d("DISPLAY2", 1920, [TCL], adapter="Intel"),
                    d("DISPLAY3", -1920, [PSC]), d("DISPLAY4", 3840, [PSC])])

    def test_assign_without_plan_uses_neighbours(self):
        ds = [pc(), d("DISPLAY3", -1920, [PSC]), d("DISPLAY4", 1920, [PSC]), d("DISPLAY5", 5760, [PSC])]
        primary, _, parsec = classify(ds)
        roles = assign_roles(primary, parsec, None)
        self.assertEqual(roles["right"].device, dev("DISPLAY4"))

    def test_assign_fails_without_two_sides(self):
        primary, _, parsec = classify([pc(), d("DISPLAY3", 1920, [PSC])])
        self.assertIsNone(assign_roles(primary, parsec, None))


if __name__ == "__main__":
    unittest.main()
