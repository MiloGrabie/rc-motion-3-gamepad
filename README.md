<img src="icone.svg" width="96" alt="">

# RC Motion 3 → manette Xbox pour Windows

Utilise la **DJI RC Motion 3** comme une manette Xbox 360 sur PC : inclinaison (roulis, tangage,
lacet), joystick, gâchette, boutons et molette, avec un écran de contrôle et des réglages.

*English: turns the DJI RC Motion 3 into a virtual Xbox 360 controller on Windows, over USB,
including tilt. Download `RC-Motion-3.exe` from the Releases and run it: it offers to install the
two drivers it needs. The interface is in French.*

Projet indépendant, ni affilié à DJI ni approuvé par DJI.

## Installation

Windows 10 ou 11, 64 bits.

1. Télécharger `RC-Motion-3.exe` dans les *Releases* et le placer dans un dossier à lui (les
   réglages sont enregistrés à côté, dans `reglages.json`). Il n'est pas signé : SmartScreen peut
   afficher un avertissement.
2. Brancher la manette en USB, l'allumer, puis lancer le programme.
3. S'il manque des pilotes, il propose de les installer. Accepter la demande d'autorisation
   administrateur de Windows. C'est à faire une seule fois par ordinateur.

Les deux pilotes installés :

- **ViGEmBus**, qui crée la manette virtuelle : l'installeur signé de Nefarius est inclus.
- **WinUSB**, qui permet de lire la manette : le pilote signé par Microsoft, déjà présent dans
  Windows. Seule l'interface USB de la RC Motion 3 est concernée. Pour l'enlever : Gestionnaire de
  périphériques > Périphériques de bus USB > *Périphérique WinUsb* > Désinstaller.

> L'installation automatique de WinUSB n'a pas encore été testée sur un PC vierge. En cas d'échec :
> [Zadig](https://zadig.akeo.ie) : *Options > List All Devices*, choisir **BULK Interface
> (Interface 0)**, vérifier l'USB ID `2CA3 1021`, choisir **WinUSB**, puis *Install Driver*. Ne pas
> choisir un autre périphérique : son pilote serait remplacé.

## Utilisation

Lancer le programme et le laisser ouvert : la manette virtuelle existe tant qu'il tourne. La RC
Motion 3 peut être branchée avant ou après, la connexion est automatique.

| RC Motion 3 | Par défaut |
|---|---|
| Joystick | Stick gauche |
| Pencher / pointer | Stick droit |
| Tourner (lacet) | Stick gauche horizontal, ajouté au joystick |
| Gâchette tirée / poussée | RT / LT |
| Photo-vidéo, mode, verrouillage, appui molette | A, B, X, Y |
| Molette | Croix haut / bas |

L'écran montre la RC Motion 3 en 3D, avec un cercle de couleur par axe de rotation, et
la manette Xbox telle que Windows la voit. **Pour changer une affectation** : cliquer sur un bouton,
une gâchette ou une direction de stick de la manette Xbox, puis choisir l'entrée en bas de la
fenêtre, ou cliquer sur *Détecter* et faire le geste.

Chaque direction de chaque entrée (joystick, roulis, tangage, lacet, gâchette) et chaque bouton peut
commander n'importe quelle sortie Xbox : stick, gâchette ou bouton.

**Angles maximaux** : sous les deux manettes, une barre par axe fixe l'angle qui pousse la sortie à
fond, séparément dans chaque sens. Glisser le curseur, ou tourner la molette de la souris : le réglage
avance de 5° en 5°.

**Appui d'une seconde sur la molette : recentre l'inclinaison** dans la position actuelle. L'entrée se
change en cliquant sur *Recentrer* à côté de la manette 3D.

Les valeurs plus rares (zones mortes, courbes, durée d'appui) se modifient dans `reglages.json`,
programme fermé.

## Depuis les sources

Python 3.10 ou plus récent :

```
pip install -r requirements.txt
python ecran.py
```

`Ecran.bat` lance la fenêtre, `Demarrer.bat` la version console, `Construire.bat` fabrique
l'exécutable dans `dist/`. Tests, sans manette : `python tests/test_manette.py`.

## Protocole

La manette (USB `2CA3:1021`) parle DUML sur une interface *bulk*. Commandes utilisées, envoyées par
`0x0A` (PC) vers `0x06` (radio), famille `0x06` :

| Commande | Rôle | Réponse |
|---|---|---|
| `F5` | Axes | état, puis gâchette, joystick X, joystick Y en `uint16` LE |
| `38` | Calibration | état, puis min / centre / max des 3 axes en `uint16` LE |
| `7B` | Boutons | octet 1 : `08` photo, `04` mode, `02` verrouillage, `10` molette ; octets 3-4 : position de la molette (12 bits, 16 par cran) |
| `B1` + `0C` / `0D` | Active / arrête l'envoi de l'orientation | l'argument reçu |

Une fois activée, l'orientation arrive environ 50 fois par seconde dans `03/2B`, en `float32` LE :
quaternion (w, x, y, z), magnétomètre (3), accéléromètre en g (3), gyroscope (3). Repère : x avant,
y droite, z bas.

Attention : envoyée sans argument, `B1` interprète l'octet suivant de la trame (le CRC) comme
argument. Ne pas sonder ces commandes au hasard.

## Remerciements

[dji-firmware-tools](https://github.com/o-gs/dji-firmware-tools) et
[dji-rc-joystick](https://github.com/gregszero/dji-rc-joystick) pour la documentation de DUML,
[ViGEmBus](https://github.com/nefarius/ViGEmBus) et
[vgamepad](https://github.com/yannbouteiller/vgamepad) pour la manette virtuelle.

## Licence

[MIT](LICENSE). Les composants inclus dans l'exécutable gardent la leur :
[LICENCES-TIERS.txt](LICENCES-TIERS.txt).
