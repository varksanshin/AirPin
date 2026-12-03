"""RayNeo Spatial V0.1: raw sensor diagnostic, no display or cursor changes."""
import csv
import time
from pathlib import Path
from ctypes import byref
import numpy as np
from airpin.imu_tracker import ImuTracker, RAYNEO_Event, EVT_IMU, EVT_DETACHED

class Recorder(ImuTracker):
    def _poll_loop(self):
        evt = RAYNEO_Event()
        while self._running:
            if self.sdk.Rayneo_PollEvent(self.ctx, byref(evt), 5) != 0:
                continue
            if evt.type == EVT_DETACHED:
                self.connected = False
                return
            if evt.type != EVT_IMU or not evt.data.imu.valid:
                continue
            s = evt.data.imu
            now = time.perf_counter()
            with self._lock:
                self.rows.append((now, self.phase, int(s.tick), int(s.count),
                                  *s.gyroRad, *s.gyroDps, *s.acc))

def main():
    tracker = Recorder()
    tracker.rows = []
    tracker.phase = "waiting"
    path = Path(__file__).resolve().parent / time.strftime("diagnostic_%Y%m%d_%H%M%S.csv")
    phases = [
        ("calibration", 10, "Posez les lunettes sur une table, immobiles."),
        ("yaw", 15, "Portez les lunettes. Tournez lentement a gauche, au centre, a droite, au centre."),
        ("pitch", 15, "Regardez lentement en haut, au centre, en bas, au centre."),
        ("roll", 15, "Inclinez la tete vers chaque epaule, puis revenez au centre."),
        ("still", 60, "Posez les lunettes sur la table et ne les touchez plus."),
    ]
    try:
        tracker.start()
        for phase, seconds, instructions in phases:
            print("\n" + instructions, flush=True)
            input("Appuyez sur Entree quand vous etes pret...")
            with tracker._lock:
                tracker.phase = phase
            start = time.perf_counter()
            while time.perf_counter() - start < seconds:
                if not tracker.connected:
                    raise RuntimeError("Lunettes deconnectees")
                print(f"\r{phase}: {max(0, seconds-int(time.perf_counter()-start)):2d} s restantes", end="", flush=True)
                time.sleep(0.25)
            with tracker._lock:
                tracker.phase = "waiting"
            print()
    finally:
        tracker.stop()
        with tracker._lock:
            rows = list(tracker.rows)
        if rows:
            origin = rows[0][0]
            calibration = np.array([r[4:7] for r in rows if r[1] == "calibration"])
            bias = calibration.mean(axis=0) if len(calibration) else np.full(3, np.nan)
            with path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["host_seconds","phase","device_tick","count","gx_rad","gy_rad","gz_rad","gx_dps","gy_dps","gz_dps","ax","ay","az","gx_corrected","gy_corrected","gz_corrected"])
                for r in rows:
                    writer.writerow([r[0]-origin,*r[1:],*(np.array(r[4:7])-bias)])
            print("\nFichier:", path)
            print("Echantillons:", len(rows), "Biais rad/s:", bias)
        else:
            print("Aucune donnee IMU recue.")

if __name__ == "__main__":
    main()
