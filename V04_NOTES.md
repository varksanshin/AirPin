# RayNeo Spatial V0.4 : trois vrais écrans ancrés dans l'espace

## Principe

```
Windows :   [ gauche : Parsec ][ centre : écran du PC ][ droite : Parsec ][ lunettes ]
Lunettes :        panneau gauche  ·  panneau central  ·  panneau droit   (arc de cercle)
```

- Windows voit **trois vrais moniteurs**. On glisse les fenêtres de l'un à
  l'autre normalement, sans aucune duplication.
- Le pilote Parsec Virtual Display (déjà installé) fournit les deux écrans
  latéraux en 1920×1080. Les écrans Parsec existants (par exemple celui de
  ParsecVDisplay.exe) sont réutilisés. Seuls les écrans manquants sont créés,
  et seuls ceux-là sont supprimés à la fermeture.
- Les lunettes sont placées tout à droite dans la disposition Windows : le
  curseur n'y arrive qu'en dépassant l'écran droit.
- Le curseur Windows est dessiné dans la capture avec sa vraie forme (flèche,
  texte, redimensionnement…). **Le curseur système n'est jamais modifié.**
- Le panneau qui contient le curseur est entouré d'un cadre bleu.
- Le suivi de tête est celui de la V0.3.5 (gravité et stabilisation).

## Architecture : trois processus

| Processus | Rôle | Pourquoi |
|---|---|---|
| `spatial_v04.py` | OpenGL, capture, rendu | — |
| `imu_worker.py` | SDK RayNeo (mono-thread) | Plantages natifs du SDK (V0.3.4) |
| `display_worker.py` | Écrans Parsec, disposition, restauration | Plantages natifs pendant les changements de topologie |

Si l'application plante, `display_worker` détecte la fermeture du pipe,
supprime les écrans virtuels et restaure la disposition. Un fichier d'état
(`logs/display_state.json`) permet en dernier recours d'exécuter
`Restaurer-Ecrans-V04.bat`.

## Bugs trouvés et corrigés pendant le développement

1. **Corruption mémoire avec le pilote Parsec** (présente aussi dans l'ancien
   `virtual_display.py`) :
   - Un `DeviceIoControl` overlapped qui dépassait son délai rendait la main.
     Python libérait alors les tampons pendant que le pilote les utilisait
     encore, d'où un plantage aléatoire plus tard.
   - Correction : annulation de l'opération, puis attente réelle de sa fin
     avant de libérer les tampons.
2. **Annuler une suppression d'écran l'empêche de se faire.** Une suppression
   prend jusqu'à 3 s, d'où un délai de 15 s pour l'ajout et la suppression.
3. **Les noms `\\.\DISPLAYn` changent à chaque modification de topologie.**
   Les écrans sont maintenant identifiés par leur identité : écran principal,
   EDID TCL03D4 des lunettes, EDID PSCCDD0 de Parsec.
4. **Appels Win32 non typés en 64 bits** (handles tronqués) : tout est typé
   dans `parsec_vdd.py` et `displays.py`. `DEVMODEW` a désormais sa taille
   exacte (220 octets).

## V0.4.1 : correctif « lunettes en mode DUPLIQUER »

Votre configuration habituelle : les lunettes dupliquent un écran virtuel
Parsec (celui de ParsecVDisplay.exe), et non l'écran du PC.

5. **Faux refus au démarrage.** La V0.4 croyait que les lunettes dupliquaient
   l'écran du PC.
   - Correction : l'écran qui alimente les lunettes est reconnu par tous ses
     moniteurs. Le programme force alors le mode Étendre lui-même, sans
     Win+P.
   - Le refus ne reste que si les lunettes dupliquent réellement l'écran
     principal.
6. **Écran droit placé après les lunettes** (x = 5760 au lieu de 1920).
   - Cause : Windows ne sépare le miroir qu'à l'ajout d'un écran virtuel.
     L'écran Parsec libéré devenait alors un troisième écran latéral, et
     l'attribution des rôles se basait sur l'ordre de la liste.
   - Correction : la topologie est relue après chaque création, si bien
     qu'un seul écran est créé au lieu de deux.
   - Les rôles sont attribués d'après les positions prévues.
   - Un éventuel écran Parsec en trop est rangé à droite des lunettes.
   - Vérifié avec les lunettes branchées : gauche -1920, PC 0, droite 1920,
     lunettes 3840. Rendu à 60 FPS et écrans restaurés à l'identique.
   - 7 tests automatiques ajoutés (`tests/test_workspace_layout.py`), dont le
     cas exact du journal fautif.

## Performances mesurées (ce PC)

| Mesure | Valeur |
|---|---|
| Rendu | 60 FPS |
| Capture, les 3 panneaux visibles | 23 FPS chacun (BitBlt, environ 41 ms par capture en parallèle) |
| Capture, panneaux hors du champ de vision | 2 FPS |
| Capture d'un panneau visible quand un autre est hors champ | 26 FPS |

## Réglages (`config.py`)

- `PANELS` : écran, angle (`yaw_deg`, `None` = automatique), hauteur
  (`pitch_deg`), distance et taille (`scale`) de chaque panneau.
- `PANEL_GAP_DEG` : espace entre les panneaux.
- `CAPTURE_FPS` : cadence de capture.

## Tests

- `Tests-V04.bat` : 62 tests automatiques.
- Tests de bout en bout sur ce PC (rendu sur l'écran du PC, lunettes en mode
  dupliquer) : 2 exécutions, aucun plantage, écrans restaurés à l'identique.

## À vérifier physiquement

1. Rien à préparer : si les lunettes dupliquent un écran Parsec, le programme
   passe lui-même en mode Étendre (et restaure tout à la fermeture).
2. `Lancer-V04.bat` : barre verte, puis mettre les lunettes et Ctrl+Alt+R.
3. Tourner la tête à gauche et à droite : les trois panneaux doivent rester
   fixes.
4. Glisser une fenêtre du centre vers la gauche et la droite. Vérifier le
   curseur et le cadre bleu.
5. Quitter (Ctrl+Alt+Q) : les écrans virtuels disparaissent et la
   disposition revient. En cas de problème : `Restaurer-Ecrans-V04.bat`.

## Pistes suivantes

- La capture à 23 FPS avec trois panneaux visibles : passer à DXGI Desktop
  Duplication (GPU) pour atteindre 60 FPS.
- Ajustement des panneaux en direct (raccourcis), puis interface V0.5.

## V0.4.2 : dérive vers la gauche et écrans latéraux obliques

Problèmes signalés pendant le test physique de la V0.4.1 :
- l'écran glisse lentement vers la gauche ;
- les écrans latéraux paraissent obliques, avec un décalage vers le bas à
  gauche.

7. **Glissement vers la gauche** de 0,2 à 0,3 °/s, mesuré dans le journal du
   test.
   - Cause : le gyroscope n'y est pour rien. Son biais calibré est d'environ
     0,005 °/s.
   - Le coupable est la correction de gravité de la V0.3.5. Elle apprend un
     biais au fil des mouvements de tête. Quand la tête s'incline, une partie
     de ce biais se retrouve sur l'axe vertical. La gravité ne voit pas cet
     axe, donc rien ne la corrigeait.
   - Dans le journal, cette part explique 80 à 90 % de la dérive mesurée.
   - Correction : le biais appris reste toujours perpendiculaire à la
     verticale.
   - La simulation de l'état du journal donnait 12,8° de dérive en 60 s ;
     elle donne maintenant moins de 0,5°.
8. **Écrans latéraux obliques.**
   - Cause : le recentrage (Ctrl+Alt+R) prenait l'orientation complète de la
     tête, y compris son inclinaison vers le bas (environ 17° en regardant le
     PC). Tout l'arc des panneaux tournait autour d'un axe penché.
   - Correction : le recentrage est maintenant à niveau. Il ne garde que la
     direction horizontale, la verticale venant de la gravité.
   - L'arc est placé à la hauteur du regard. Les panneaux, sur un cône
     autour de vous, vous font face sans être penchés.
   - Le journal indique la hauteur de l'arc à chaque recentrage.
9. Tests : 73 tests automatiques, dont les rotations combinées avec retour à
   l'orientation initiale et des lunettes calibrées posées de travers.
   Lanceur : `Lancer-V042.bat`.

## V0.4.3 : « Windows n'a pas activé l'écran virtuel Parsec 0 »

Problème signalé : le 04/12, au démarrage, les lunettes dupliquaient l'écran
du PC, et le programme s'arrêtait sur ce message. Après la fermeture, les
lunettes restaient en mode Étendre.

10. **Écran virtuel cloné par Windows.**
    - Le pilote Parsec créait bien l'écran. Le journal Windows indique « Monitor
      creation finished » pour chaque essai.
    - Mais Windows le **dupliquait sur la sortie des lunettes**, comme dans la
      configuration habituelle de la veille. Aucun nouvel écran n'apparaissait,
      et le programme abandonnait au bout de 8 s.
    - « Étendre » (`SDC_TOPOLOGY_EXTEND`) ne séparait pas ce clone, car Windows
      réutilise la topologie mémorisée pour cet ensemble d'écrans.
    - Correction : nouveau module `airpin/display_config.py`, qui pilote
      directement la topologie (QueryDisplayConfig / SetDisplayConfig).
    - Chaque écran d'un groupe dupliqué reçoit sa propre source. Les écrans
      qui en ont déjà une ne bougent pas : l'écran principal et sa position
      restent intacts.
    - Les écrans désactivés volontairement restent désactivés.
    - Les écrans sont reconnus par leur identité réelle. Un écran Parsec cloné
      est annoncé via l'adaptateur Intel, et ses chemins libres via
      l'adaptateur Parsec avec un autre numéro.
    - Le programme attend désormais l'apparition du **moniteur** Parsec, cloné
      ou non, et plus celle d'un nouvel écran.
11. **Restauration exacte.**
    - La topologie complète est sauvegardée au lancement, groupes dupliqués
      compris, puis remise à l'identique à la fermeture.
    - Elle est aussi écrite dans `logs/display_state.json` avant toute
      modification. Après un plantage, `Restaurer-Ecrans-V04.bat` (ou le
      lancement suivant) la remet en place.
    - Vérifié sur ce PC :
      - départ en Dupliquer avec le PC : 3 écrans, puis retour exact en
        Dupliquer ;
      - Parsec cloné sur les lunettes : clone séparé ;
      - processus tué brutalement : `--restore` supprime les écrans virtuels
        et remet le mode Dupliquer.
12. Tests : 81 tests automatiques, dont `tests/test_display_config.py`, qui
    reproduit les chemins réels de ce PC. Lanceur : `Lancer-V043.bat`.

## V0.4.4 : écrans qui se chevauchent

13. **Chevauchement des panneaux** après un recentrage en regardant vers le
    bas. Dans le journal du test, la hauteur de l'arc allait de -8° à -35°.
    - Cause : un arc relevé ou abaissé forme un cône. Les panneaux y sont plus
      proches de l'axe vertical et couvrent donc un angle horizontal plus
      grand.
    - L'espacement restait calculé comme pour un arc à niveau :
      chevauchement de 1,3° à -17° et de 6,3° à -29°.
    - Correction : la largeur angulaire de chaque panneau est calculée à la
      hauteur réelle de l'arc, depuis ses coins.
    - La disposition est recalculée à chaque recentrage, et le journal
      l'indique.
    - L'écart entre panneaux reste exactement `PANEL_GAP_DEG` (2°) quelle que
      soit la hauteur.
    - Testé de -45° à +45° et pour trois niveaux de zoom, avec les coins
      calculés par la même transformation que le rendu.
    - 83 tests automatiques. Lanceur : `Lancer-V044.bat`.
