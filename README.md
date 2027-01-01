<div align="center">

# SchémANC

**Dessiner une filière d'assainissement non collectif dans QGIS, l'imprimer et l'échanger**

[![Version](https://img.shields.io/badge/version-1.0.2-blue)](metadata.txt)
[![QGIS](https://img.shields.io/badge/QGIS-3.44%20et%204-green?logo=qgis&logoColor=white)](https://qgis.org)
[![Licence](https://img.shields.io/badge/licence-GPL%20v3-orange)](LICENSE)
[![Compatible Flash-ANC 1.0](https://img.shields.io/badge/Flash--ANC%201.0-compatible-00A58F)](https://github.com/Cartoyoyo/Flash-ANC)

[À quoi ça sert](#à-quoi-ça-sert) · [Installation](#installation) · [Première filière](#première-filière) · [Réglages](#les-réglages) · [Ouvrages et conduites](#ouvrages-et-conduites) · [Échanger](#échanger-une-filière) · [English](#english)

</div>

![Une filière dessinée sur la photo aérienne, avec la fiche de la fosse ouverte](images/fiche.png)

*Sur toutes les images, la filière et son auteur sont fictifs : cette installation n'existe pas. Le bâtiment est public. Photo aérienne : © IGN, Géoplateforme.*

## À quoi ça sert

**Réaliser un schéma de filière ANC clair, lisible et standardisé prend vite du temps. SchémANC simplifie ce travail.** C'est l'**implémentation libre** du modèle d'échange [Flash-ANC](https://github.com/Cartoyoyo/Flash-ANC) : une extension QGIS gratuite.

SchémANC est **compatible Flash-ANC 1.0** : il lit et écrit les fichiers d'échange, et renvoie les identifiants reçus ([ce que veut dire ce niveau](https://github.com/Cartoyoyo/Flash-ANC/blob/main/identite_visuelle/CHARTE_UTILISATION.md#les-niveaux-de-compatibilit%C3%A9)).

Que vous soyez **SPANC**, **bureau d'études**, **constructeur** ou **installateur**, vous dessinez directement sur la carte, dans un panneau à droite de QGIS. Le plugin sert à :

- **créer** des schémas de filières d'assainissement non collectif ;
- **imprimer** la filière sur une carte ;
- **transmettre** votre travail à celui qui en a besoin, sans qu'il ait à le redessiner ;
- **tenir à jour l'inventaire** de votre patrimoine ANC.

### Comment ça marche

Chaque ouvrage est un **symbole standardisé**, vu de dessus, que vous posez sur la carte. Vous reliez les ouvrages par des **conduites**, tracées dans le sens de l'eau. La couleur et le motif du trait disent ce qui circule : rouge pour les eaux usées, bleu pour les eaux pluviales, gris pour la ventilation. Ces symboles sont ceux de Flash-ANC : tout le monde lit le même dessin, à l'écran comme sur le plan imprimé.

### Ce que fait le plugin

- ✅ **Une bibliothèque métier complète :** 67 ouvrages (prétraitement, traitement, dispositifs agréés, regards, évacuation, ventilation) et 11 conduites, avec le sens d'écoulement. [Voir la liste](#ouvrages-et-conduites).
- ✅ **Un dessin fluide :** les conduites s'accrochent aux entrées et aux sorties, ou en piquage sur une autre conduite. Elles suivent les ouvrages que vous déplacez ou tournez, l'ouvrage suit le bout relié que vous tirez, et se coupent toutes seules quand vous insérez un ouvrage dessus. Un seul Ctrl+Z annule tout le geste.
- ✅ **Un panneau clair :** en haut, votre projet (**Nouveau**, **Ouvrir**) et les échanges (**Importer**, **Exporter**) ; en dessous, la filière et le dessin. Le dernier projet revient à l'ouverture du panneau.
- ✅ **Plusieurs filières sous la main :** prenez-en une dans la liste, ou avec **Choisir** directement [sur la carte](#changer-de-filière).
- ✅ **Moins d'erreurs de filière :** si vous dessinez loin de la filière en cours, ou placez une filière près d'une autre, SchémANC [demande](#nouvelle-filière-ou-existante-) s'il faut en créer une nouvelle.
- ✅ **Les fonds de l'IGN :** cadastre, photo aérienne et Plan IGN s'ajoutent si le projet QGIS est vide. La commune est trouvée à partir du point cliqué.
- ✅ **Suivi et fiches techniques :** quatre états (supposé, vu, projeté, hors service), une fiche pour chaque ouvrage et chaque conduite, et plusieurs filières dans un seul fichier GeoPackage. Tout ce que vous posez démarre en « Supposé ».
- ✅ **Des dessins signés :** vous donnez une fois votre nom ou vos initiales, votre organisme et votre métier. SchémANC signe ensuite à votre place, avec la date.
- ✅ **Un plan PDF à l'échelle :** en A4 paysage ou portrait, avec vos couches affichées dans QGIS, le nord, la barre d'échelle, la source des fonds et une légende limitée aux types présents.
- ✅ **Échange et confidentialité :** import et export au format Flash-ANC 1.0, en GML ou en GeoPackage. La parcelle, les commentaires, le nom et les initiales ne sont jamais transmis à l'export.

Il faut QGIS 3.44 ou plus récent, QGIS 4 compris, sans rien d'autre à installer. Le plan reste un **schéma indicatif** : il n'a pas la valeur d'un plan de récolement.

## En images

| Poser un ouvrage | Relier par des conduites |
|:---:|:---:|
| ![Palette des ouvrages](images/poser.png) | ![Liste des conduites](images/relier.png) |
| **Relire une filière reçue** | **Imprimer le plan** |
| ![Filière importée](images/importer.png) | ![Plan au format PDF](images/plan.png) |

| Nouvelle filière ou existante ? | Les réglages |
|:---:|:---:|
| ![La question posée loin de la filière en cours](images/question.png) | ![Les deux onglets des réglages](images/reglages.png) |

## Installation

Il faut QGIS 3.44 ou plus récent, QGIS 4 compris. Aucune autre installation n'est nécessaire.

### Par le gestionnaire d'extensions

1. Dans QGIS, ouvrez *Extensions → Installer/Gérer les extensions → Toutes*.
2. Cherchez **SchémANC**, puis cliquez **Installer**.

Le gestionnaire installe la version publiée sur [plugins.qgis.org](https://plugins.qgis.org/plugins/SchemANC/). Elle peut être en retard sur ce dépôt.

### Par ce dépôt, pour les dernières nouveautés

1. Téléchargez ce dépôt : bouton **Code**, puis **Download ZIP**.
2. Décompressez-le et renommez le dossier obtenu en `SchemANC`.
3. Copiez ce dossier dans le dossier des extensions de votre profil QGIS. Pour le trouver : menu *Préférences → Profils utilisateur → Ouvrir le dossier du profil actif*, puis `python/plugins`.
4. Redémarrez QGIS. Dans *Extensions → Installer/Gérer les extensions → Installées*, cochez **SchémANC**.

## Première filière

1. Dans un projet QGIS vide, cliquez l'icône SchémANC, puis **Nouveau projet**. Les couches et les fonds de plan s'ajoutent.
2. Zoomez sur le lieu, cliquez **Filière**, puis l'emplacement de la filière. Vérifiez la commune et validez.
3. Avec **Ouvrage**, choisissez un type et cliquez sur la carte.
4. Avec **Conduite**, cliquez le départ, les coudes, puis l'arrivée, dans le sens de l'eau.
5. Avec **Sélection**, cliquez un ouvrage pour remplir sa fiche.
6. Cliquez **Imprimer le plan** ou **Exporter**.

### Changer de filière

La filière en cours est affichée dans le bloc **FILIÈRE**. Pour en prendre une autre :

- choisissez son numéro dans la liste : la carte zoome dessus ;
- ou cliquez **Choisir**, puis son rond, un de ses ouvrages ou une de ses conduites : sa fiche s'ouvre et la carte ne bouge pas. Échap abandonne.

### Nouvelle filière ou existante ?

SchémANC pose la question dans deux cas :

- vous dessinez un ouvrage ou une conduite **loin de la filière en cours** : continuer sur elle, ou créer une nouvelle filière ? Si une autre filière est à côté, il propose aussi de la reprendre ;
- vous placez une filière **près d'une filière existante** : la modifier, ou en créer une nouvelle ?

La distance est la même pour les deux cas : 300 m au départ. Vous la changez, ou vous coupez la question, dans [les réglages](#les-réglages), onglet **Avertissement**.

### Gestes et touches

| Geste | Effet |
|---|---|
| Tirer une icône de la palette sur la carte | Poser l'ouvrage à cet endroit |
| Glisser un ouvrage | Le déplacer, ses conduites suivent |
| Glisser un ouvrage sur une conduite | L'insérer : il s'aligne, la conduite est coupée et reliée |
| **Modifier**, avec un objet choisi | Ouvrir sa fiche |
| **Effacer**, puis un clic | Supprimer l'objet cliqué |
| **Effacer**, puis un clic sur le rond d'une filière, ou « Effacer toute la filière… » | Supprimer la filière et tout ce qu'elle contient, après confirmation |
| Glisser le rond violet | Tourner l'ouvrage, de 5° en 5°. Avec Maj : au dixième de degré |
| Glisser le bout relié d'une conduite | L'ouvrage suit, avec ses autres conduites |
| Maj et glisser ce bout | Le détacher, ou le relier ailleurs |
| Glisser un coude ou un bout libre | Le déplacer |
| Double-clic sur une conduite choisie | Ajouter un coude |
| Clic droit sur un coude | L'enlever |
| Clic droit, double-clic ou Entrée pendant un tracé | Terminer la conduite |
| Retour arrière pendant un tracé | Enlever le dernier point |
| Échap | Abandonner le tracé ou le choix d'une filière |
| Suppr | Supprimer l'objet choisi |
| Ctrl+Z, Ctrl+Y | Annuler, rétablir |

## Le projet SchémANC

SchémANC enregistre tout dans un **projet** : un fichier GeoPackage que vous créez une fois. Ce n'est pas le projet QGIS. Chaque geste y est écrit aussitôt : il n'y a pas de bouton « Enregistrer ».

- Pour en créer un autre ou ouvrir un projet existant : **Nouveau** et **Ouvrir**, en haut du panneau.
- Le dernier projet ouvert revient à l'ouverture du panneau, si le projet QGIS n'a pas déjà ses couches SchémANC.
- Les couches se rangent dans le groupe « SchémANC » de QGIS. Elles restent des couches normales, avec leur table d'attributs.
- Un fichier Flash-ANC 0.1 est mis à niveau à l'ouverture, avec votre accord. Une copie de l'ancien fichier est gardée à côté.

## Ouvrages et conduites

| Famille | Ouvrages |
|---|---|
| **Prétraitement** (15) | Fosse toutes eaux, FTE avec préfiltre incorporé, FTE avec décolloïdeur, fosse septique, fosse étanche, fosse artisanale, fosse sans précision, décanteur-digesteur, bac de décantation, bac à graisse, débourbeur, séparateur à hydrocarbures, préfiltre, filtre à pouzzolane, filtre « PRA » |
| **Traitement** (20) | Tranchées d'épandage, lit d'épandage, épandage, filtre à sable vertical drainé, vertical non drainé, horizontal drainé, horizontal, par septodiffuseurs, septodiffuseurs, filtre à zéolite, tertre drainé, tertre non drainé, drains, patte d'araignée, filtre épurateur, filtre épurateur à cheminement, filtre bactérien, filtre à cheminement lent, plateau bactérien, plateau absorbant |
| **Agréés** (4) | Micro-station, filtre compact, filtre à coco, filtre planté |
| **Regards** (16) | Regard, regard de contrôle, de répartition, de bouclage, de collecte, de prélèvement, té de visite, descente de toiture, siphon, siphon de sol, grille ou avaloir EP, caniveau, collecteur pluvial, vanne bidirectionnelle, pompe de relevage, chasse à auget |
| **Évacuation** (9) | Rejet, puits d'infiltration, puits perdu, puits perdu eaux pluviales, tranchées d'infiltration, lit d'infiltration, zone d'infiltration, infiltration par graviers ou galets, évacuation en attente |
| **Ventilation** (3) | Ventilation primaire, ventilation secondaire, autre ventilation |
| **Conduites** (11) | Canalisation EU, canalisation EP, canalisation sans précision, tranchée drainante, drain EP, épandage EP, tranchée filtrante de traitement, tranchée filtrante, conduite de ventilation, gaine électrique, gaine d'alimentation |

### Ce que contient chaque fiche

À part le type, rien n'est obligatoire dans la fiche d'un ouvrage ou d'une conduite : un champ vide veut dire « non renseigné ».

| Objet | Champs propres |
|---|---|
| **Prétraitement** | Volume, matériau, année de pose |
| **Traitement** | Surface, longueur, largeur, année de pose ; nombre et dimensions des tranchées pour les tranchées d'épandage, l'épandage, les drains et la patte d'araignée |
| **Dispositif agréé** | Fabricant, modèle, numéro d'agrément, capacité en EH, année de pose |
| **Regard** | Réseau, volume |
| **Évacuation** | Milieu récepteur, surface ; nombre de tranchées pour les tranchées d'infiltration |
| **Conduite** | Matériau, diamètre, écoulement (gravitaire ou refoulement), fils d'eau amont et aval, réseau, sens de l'eau |
| **Tous les ouvrages** | Type, état, orientation, taille du dessin, précision en plan et en altitude (classes A, B, C), commentaire |

Un champ de tranchée déjà rempli dans un fichier reçu reste affiché.

**Matériaux des fosses :** béton, polyéthylène, polyester (PRV), maçonné, inconnu.
**Matériaux des conduites :** PVC, PVC annelé, PE, PP, fonte, acier, grès, terre cuite, béton, fibrociment, inconnu.

**Fiche de la filière** (bouton **Fiche**, à côté de la liste des filières) : numéro, commune, nature du plan (schéma indicatif ou plan de récolement), capacité en EH.

## Les réglages

Ils s'ouvrent avec le bouton en haut du panneau, ou par *Extensions → SchémANC → Réglages…*. Le bouton **À propos** est en bas de la fenêtre.

- **Onglet Technicien :** votre nom ou vos initiales, votre organisme et votre métier.
- **Onglet Avertissement :** la question « nouvelle filière ou existante ? » (case à cocher) et sa distance.

Les 13 métiers : SPANC, délégataire de service public, bureau d'études, architecte ou maître d'œuvre, constructeur, installateur, fabricant, entretien ou vidange, géomètre, collectivité, particulier, prestataire, autre.

## Imprimer le plan

- **Page :** A4 paysage, avec la légende à droite, ou A4 portrait, avec la légende en bas.
- **Échelle :** automatique, ou au choix 1/50, 1/100, 1/200, 1/250 et 1/500. Un message prévient si le dessin sort de la page.
- **Contenu :** la filière choisie seulement, sur les couches affichées dans QGIS, avec le nord, la barre d'échelle, la légende, les auteurs et la source des fonds. Le cadastre est cité « cadastre (DGFiP / IGN) ».
- **Ensuite :** le PDF enregistré, SchémANC propose d'ouvrir son dossier.

## Échanger une filière

| Format | Quand le choisir |
|---|---|
| **GML** | Pour l'envoyer au SPANC ou à un autre logiciel. Un schéma XSD permet de contrôler le fichier. |
| **GeoPackage** | Pour continuer le dessin dans QGIS. |

**À l'import :** le fichier est contrôlé avant d'être lu. Si la filière est déjà chez vous, SchémANC demande avant de la remplacer.

**À l'export :** l'organisme, la date du dessin, la commune et la nature du plan sont obligatoires. SchémANC signale aussi ce qui mérite d'être vérifié, par exemple une conduite qui n'arrive sur rien.

**Ce qui part :** les ouvrages, les conduites, leurs caractéristiques, la commune, et le métier, l'organisme et la date du dessin.

**Qui a dessiné, et quand :** la filière garde le nom de la première personne qui l'a dessinée. Chaque ouvrage et chaque conduite porte le nom de la dernière personne qui l'a posé ou modifié. Si Seraf dessine la filière et que Yoan ajoute un regard, le regard est à Yoan et le reste à Seraf. Une conduite coupée ou déplacée par un ouvrage garde son nom. Le plan imprimé montre « Dessiné par », puis « Modifié par », avec les dates du dessin et non celle de l'impression. Pour changer de nom : « Réglages » dans le panneau, ou Extensions > SchémANC > Réglages….

**Ce qui ne part pas à l'export :** la parcelle, les commentaires, le nom ou les initiales. Le destinataire reçoit l'organisme et la date de chaque objet, et le métier de la filière. N'écrivez pas de nom de personne dans le numéro ou l'organisme, car ils sont transmis.

La maison, les puits et les arbres ne sont pas dans la palette. Si un fichier reçu en contient, SchémANC les affiche, les garde et les renvoie à l'export.

### Services appelés sur internet

| Service | Ce qui est envoyé |
|---|---|
| Géoplateforme de l'IGN (`data.geopf.fr`) | La zone de carte affichée |
| API des communes (`geo.api.gouv.fr`) | Le point cliqué, ou le code de la commune |

Sans internet, le dessin fonctionne. Il faut alors écrire le code INSEE de la commune à la main.

## Limites

- Le plan est un **schéma indicatif**. Il n'a pas la valeur d'un plan de récolement.
- Il n'y a ni cotes ni texte libre.
- SchémANC dessine en Lambert 93. Dans un projet en Web Mercator, les icônes paraissent plus petites que les distances : le plugin propose de changer de système.
- Au 1/500 sur papier, quelques étiquettes peuvent toucher un ouvrage.
- Il n'y a pas de recherche d'adresse.
- Le plugin est prévu pour la France métropolitaine.

## Historique

| Version | Date | Contenu |
|---|---|---|
| **1.0.2** | 31/12/2026 | Un bout de conduite relié emmène son ouvrage (Maj le détache), bouton « Choisir » pour prendre une filière sur la carte, champs de tranchée réservés aux types concernés |
| **1.01** | 31/12/2026 | Ventilation et gaine électrique accrochées sur tout le pourtour des dessins, icônes revues, choix à l'import d'une filière de même numéro, signature proposée avant l'export, anciens fichiers Flash-ANC reçus sans rien supprimer de ce qu'ils ne décrivent pas, fichiers d'une version 1.x plus récente jamais refusés, panneau revu (projet et échanges), dernier projet rouvert, question « nouvelle filière ou existante ? » à distance réglable, réglages en deux onglets, fenêtre « À propos » refaite, source du cadastre citée sur le plan |
| **1.0** | 27/12/2026 | Première version : dessin, fiches, plan PDF, import et export Flash-ANC 1.0 |

## English

SchémANC is a free QGIS plugin to draw on-site wastewater systems (septic tanks, treatment units, soil infiltration) in France. It is the free implementation of the [Flash-ANC](https://github.com/Cartoyoyo/Flash-ANC) exchange model. The interface is in French.

- **Panel**: your project (new, open) and the exchanges (import, export) at the top. The last project reopens with the panel.
- **Draw**: 67 types of structures and 11 types of pipes. Pipes snap to inlets and outlets, and follow when you move a structure; dragging a connected pipe end moves its structure (Shift detaches it). The **Choisir** button picks another system on the map. One Ctrl+Z undoes the whole action. When you draw far from the current system, or place a new one close to another, SchémANC asks what to do (300 m by default, adjustable, can be turned off).
- **Print**: a scaled A4 PDF plan, landscape or portrait, with a legend limited to the types in use.
- **Describe**: a form for each structure and pipe (volume, material, diameter, invert levels, accuracy), four states, and 13 trades to say who drew the plan.
- **Exchange**: import and export in the open [Flash-ANC](https://github.com/Cartoyoyo/Flash-ANC) format (GML or GeoPackage). The parcel number and the comments are never exported. SchémANC is **Flash-ANC 1.0 compatible**.

It requires QGIS 3.44 or later, including QGIS 4. Install it from the QGIS plugin manager (search for SchémANC). The version on [plugins.qgis.org](https://plugins.qgis.org/plugins/SchemANC/) may be older than this repository: for the latest features, copy this repository as a folder named `SchemANC` into the `python/plugins` folder of your QGIS profile, restart QGIS and enable the plugin.

## Auteur et licence

**Yoan Laloux** · [LinkedIn](https://www.linkedin.com/in/ylaloux/) · [GitHub](https://github.com/Cartoyoyo)

- **Le code** est sous licence [GPL v3](LICENSE).
- **Le format et les symboles** viennent de Flash-ANC, sous [Licence Ouverte Etalab 2.0](format/LICENCE_FLASH_ANC.md).

Les retours, les idées et les remontées de bugs sont les bienvenus : ouvrez une [discussion](https://github.com/Cartoyoyo/SchemANC/issues).
