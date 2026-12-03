# RayNeo Spatial V0.3.5 : correction de la dérive vers le haut et stabilisation

## 1. L'écran dérive vers le haut

### Mesure (log `spatial_20261203_222757.log` du test V0.3.4)

Après le recentrage (t = 21 s), l'orientation reste stable, puis le pitch
glisse régulièrement de −3,5° à −17° entre 44 s et 60 s, soit environ
0,8°/s. Le yaw et le roll restent stables. Une rotation de tête vers le bas
fait monter l'écran.

### Cause

La V0.2 corrigeait le pitch et le roll avec l'accéléromètre (filtre
complémentaire). Depuis la V0.3.1, le quaternion intègre **uniquement le
gyroscope** : le moindre biais résiduel en pitch (le biais du gyroscope
change quand les lunettes chauffent sur la tête) s'accumule sans aucune
correction.

### Correction

`gravity_feedback()` dans `airpin/quaternion_tracking.py` est un filtre de
type Mahony :

- La référence « haut » est l'accélération moyenne mesurée pendant la
  calibration.
- À chaque échantillon, l'écart entre la gravité prédite et la gravité
  mesurée corrige la vitesse angulaire (`GRAVITY_KP = 0.5`). L'intégrale de
  cet écart apprend le biais résiduel (`GRAVITY_KI = 0.05`).
- Une accélération linéaire (|a| s'écarte de plus de 15 % de g) est ignorée.
- Le yaw n'est pas touché, par construction : la gravité ne l'observe pas.

Vérifications :

- Les axes de l'accéléromètre et du gyroscope sont identiques, signes
  compris. Vérifié sur le CSV V0.1 : erreur médiane de gravité inférieure à
  1° pendant les rotations pitch, yaw et roll, contre 40° à 50° avec un axe
  inversé.
- Avec un biais injecté de −0,8°/s : sans correction, plus de 20° d'erreur en
  30 s. Avec correction, moins de 0,2°, et le biais est appris.
- Rejeu des vrais mouvements (CSV) avec ce biais : erreur médiane de 10° et
  plus sans correction, moins de 2° avec.
- Sur les lunettes posées : erreur de gravité de 0,01° à 0,13° sur 20 s.

## 2. L'écran tremble quand on est immobile

`airpin/stabilizer.py` applique un filtre adaptatif « One Euro » sur le
quaternion :

- Tête immobile : coupure à 0,6 Hz, le tremblement est filtré.
- Tête en mouvement : la coupure monte avec la vitesse (`STABILIZER_BETA = 20`).

| β | Retard à 60°/s | Réduction du tremblement |
|---|---|---|
| 8 | 18 ms | ×15 |
| **20 (choisi)** | **7 ms** | **×7,7** |
| 40 | 4 ms | ×4,6 |

Sur les lunettes posées, le tremblement affiché passe de 0,0005° à 0,0001°
(médiane par pose). Le vrai test, lunettes portées, reste à faire.

**Ctrl+Alt+S** active ou désactive la stabilisation pour comparer. Le log
`[RUN]` affiche toutes les 5 s le tremblement brut et le tremblement affiché.

Autres réglages : minuterie Windows à 1 ms (cadence d'affichage plus
régulière). Le débit de poses reste d'environ 97/s : cette minuterie ne l'a
pas augmenté.

## Réglages (`config.py`)

| Réglage | Effet |
|---|---|
| `GRAVITY_KP` | Plus haut : retour plus rapide à l'horizontale. Plus bas : plus doux. |
| `STABILIZER_MIN_CUTOFF` | Plus bas : plus stable à l'arrêt, mais plus de « flottement ». |
| `STABILIZER_BETA` | Plus haut : moins de retard en mouvement, mais moins de filtrage. |

## Tests

`Tests-V035.bat` : 48 tests automatiques.

## À vérifier physiquement

1. `Lancer-V035.bat`, attendre la barre verte, mettre les lunettes,
   Ctrl+Alt+R.
2. Rester immobile 1 à 2 minutes : l'écran ne doit plus monter.
3. Comparer le tremblement avec Ctrl+Alt+S (ON/OFF).
4. Envoyer le `logs/spatial_*.log` si quelque chose ne va pas.

## Limite connue

La gravité ne corrige pas le yaw. Une lente dérive horizontale reste possible
sur de longues durées. Piste suivante : magnétomètre ou recentrage automatique.
