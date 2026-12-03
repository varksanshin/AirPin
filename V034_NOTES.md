# RayNeo Spatial V0.3.4 : analyse et correctifs

## Symptôme (V0.3.3)

```
[IMU] IMU: keep glasses stationary for 3 seconds to calibrate.
RuntimeError: IMU indisponible ou calibration expiree
```

## Cause réelle, mesurée sur les lunettes

Le processus IMU **plantait dans le code natif** (`access violation` ou
`0xC0000008 STATUS_INVALID_HANDLE`) peu après `Rayneo_Start`. Comme le plantage
a lieu dans du code natif, il ne laisse aucune trace Python, d'où le message
générique côté parent.

Un `faulthandler` a capturé la pile au moment du plantage : le thread IMU est
dans `Rayneo_PollEvent` pendant que le thread principal attend un verrou Python
(`threading.Event.wait`). Mesures avec les lunettes branchées :

| Modèle de threads | OK | Plantage |
|---|---|---|
| Worker V0.3.3 d'origine (thread de poll + `Event.wait`) | 0 | 1 / 1 |
| Thread de poll + thread principal en `Event.wait` | 3 | 3 |
| SDK entier dans un thread dédié, principal en attente | 0 | 6 |
| SDK et `PollEvent` dans le **thread principal, aucun autre thread** | 15 | 0 |
| Worker V0.3.4 (console) | 6 | 0 |
| Chaîne complète parent → pipe → worker V0.3.4 | 6 | 0 |
| `spatial_v034.py` complet (OpenGL + capture + IMU) | 3 | 0 |

Le même défaut explique probablement les « Segmentation Fault » des V0.3.1 et
V0.3.2 attribués à `pygame.display.set_mode()` : SDL crée des threads et des
attentes pendant que le thread IMU est dans le SDK. La V0.2 fonctionnait
« par chance », parce que son thread principal attendait surtout dans `Sleep`.
Même en V0.2, un plantage aléatoire a été reproduit une fois sur une
quinzaine d'exécutions.

## Réponses aux questions posées

| Question | Réponse |
|---|---|
| Pourquoi la calibration ne se termine pas ? | Le worker meurt avant (plantage natif). |
| Les données IMU arrivent-elles ? | Oui : 496 à 497 Hz dès le démarrage. |
| Seuil de calibration trop strict ? | Non pour des lunettes posées (gyro au repos 0,002 rad/s). En revanche, un seul pic (jusqu'à 0,018 rad/s mesuré) relançait les 3 s : il est maintenant toléré. |
| Les pipes fonctionnent-ils ? | Oui. Bug latent corrigé : le pipe était en cp1252, donc un caractère non encodable tuait le worker. Il est maintenant forcé en UTF-8. |
| Le processus enfant s'arrête-t-il prématurément ? | Oui, par plantage natif. Le code de sortie est désormais journalisé et expliqué. |
| Une exception de thread passe-t-elle inaperçue ? | C'était possible. Le worker n'a plus de thread, et `ImuTracker` capture et journalise toute exception de thread. |
| Faut-il garder les handles `os.add_dll_directory` ? | Ce n'était pas la cause, mais ils sont conservés par sécurité. |
| Le SDK pose-t-il problème dans un processus secondaire ? | Non. Le problème vient des threads, pas du processus. |

## Changements

- `imu_worker.py` : strictement mono-thread (`ImuTracker.start(threaded=False)`
  plus `poll_once()`). L'arrêt est détecté par `PeekNamedPipe` sans thread.
  Le worker a un verrou anti-doublon, un log persistant
  (`logs/imu_worker_*.log`), un `faulthandler` (`logs/imu_crash_*.txt`), des
  statistiques JSON à 2 Hz et des codes de sortie explicites.
- `airpin/imu_tracker.py` : `poll_once()`, diagnostics (nombre d'échantillons,
  fréquence, codes `PollEvent`, types d'événements SDK, résultats des appels SDK
  avec `Rayneo_ResultToString`, erreurs de thread). Le mode threadé reste
  disponible pour `main.py` (V0.2).
- `airpin/gyro_calibration.py` : même seuil (0,015 rad/s) et même fenêtre
  (1 500 échantillons) qu'en V0.2. Un vrai mouvement (> 0,05 rad/s) réinitialise
  et est compté. Un pic isolé est ignoré.
- `airpin/isolated_tracker.py` : environnement UTF-8, lecteur de pipe
  protégé, dernière statistique conservée, code de sortie enregistré,
  `diagnose_failure()` qui explique la cause en français, arrêt forcé si le
  worker ne répond pas.
- `spatial_v034.py` : barre de progression de la calibration sur les lunettes
  (rouge = aucune donnée, verte = progression), état de l'IMU chaque seconde,
  log complet dans `logs/spatial_*.log`, détection d'arrêt du flux de poses.
  Options : `--display N`, `--timeout S`, `--duration S`, `--gl-only`.

Le calcul de rotation (quaternions) n'a **pas** été modifié : aucune
correction majeure mélangée. 18 tests le valident déjà : rotations combinées,
retour à l'orientation initiale, recentrage et sens de l'inversion yaw/pitch.

## Tests

- `Tests-V034.bat` : 36 tests automatiques, sans lunettes. Ils incluent le
  rejeu du CSV V0.1 réel (`tests/fixtures/imu_v01_excerpt.csv.gz`).
- `Test-IMU-V034.bat` : l'IMU seule pendant 20 s, sans OpenGL.
- `Test-OpenGL-V034.bat` : OpenGL seul (écran vert).
- `Lancer-V034.bat` : l'application.

## À vérifier physiquement

1. `Test-IMU-V034.bat`, lunettes posées : `cal=100%` vers 3 s et
   `WORKER EXIT code=0`.
2. `Lancer-V034.bat` : barre verte, puis l'écran flottant. Mettre les lunettes,
   puis Ctrl+Alt+R.
3. Rotations combinées (diagonales) : l'écran doit rester ancré.
   Ctrl+Alt+I ou Ctrl+Alt+P si un sens est inversé.
4. En cas de problème : envoyer `logs/spatial_*.log`, `logs/imu_worker_*.log`
   et un éventuel `logs/imu_crash_*.txt`.

## Pistes suivantes (V0.3.5)

- Débit de poses d'environ 96/s (cible 120/s). C'est suffisant pour un rendu à
  60 FPS, mais la boucle du worker peut être resserrée.
- Fusion gyroscope + accéléromètre (Mahony) sur le quaternion, pour corriger
  l'inclinaison par la gravité. Le yaw restera sans référence absolue.
