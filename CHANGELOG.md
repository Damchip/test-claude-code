# Changelog — Carto Matcher

La version est affichée dans l'en-tête de l'interface (à côté de « local · hors-ligne »)
et dans la fenêtre noire au démarrage.

## v1.92.2
- Cartes 2D : le repérage des cartes douteuses ne se laisse plus tromper par une valeur aberrante (une liste
  d'identifiants avec un 62731 au milieu passait pour régulière).
  Sur l'EDC17CV41 : 768 cartes sûres dont 759 vraies ; 21 douteuses, dont 12 vraies — « douteuse » veut dire « à vérifier ».

## v1.92.1
- Cartes 2D : la liste des tables à compteurs passe de 3 000 à 6 000 (un Bosch MG1CP777 en porte plus de 5 000) ;
  quand elle est encore coupée, l'outil le dit.
- Une carte 2D aux valeurs en dents de scie (le plus souvent une liste triée d'identifiants) est marquée
  « douteuse » et rangée en fin de liste.

## v1.92.0
**Cartes 2D : vraie détection sur les Bosch, courbe lisible**
- Détection des tables « à compteurs » (rangement Bosch) : sur un EDC17CV41, 789 cartes 2D trouvées dont 771
  vraies, là où l'ancienne recherche en donnait 2 sur 80. Ordre des octets trouvé tout seul, liste complète.
- Les fichiers qui ne sont pas rangés ainsi gardent l'ancienne recherche, avec un avertissement sur sa fiabilité.
- Courbe : vue d'ensemble cliquable du fichier, échelle verticale automatique, valeurs signées, glisser, survol.

## v1.91.0
**Outil en ligne : Cartes 2D ouvre les fiches de la base**
- « Solution de la base » dans Cartes 2D répondait « Fichiers de la fiche introuvables » en ligne. La page demande
  maintenant l'ORI et le MOD au PC de l'atelier par la passerelle, et dit pourquoi quand le PC ne peut pas répondre.

## v1.90.0
**Onglet Solutions : les tables que chaque fiche touche, nommées sans IA (PC de l'atelier)**
- **Reconnaître les tables** : pour chaque fiche Stage 1, E85 / Flexfuel, Vmax off ou DTC off, le Damos le plus
  ressemblant de la bibliothèque nomme les cartes que le MOD change. Confiance affichée : « même calculateur » ou
  « par ressemblance ».
- Les fiches sans Damos sont comptées par plateforme : la liste des Damos à trouver en premier.
- Bilan des tables les plus touchées par prestation, filtre par véhicule ou par carte.

## v1.89.0
**Réglages : choix du modèle d'IA**
- Liste **Modèle d'IA** (Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2, Sonnet 4.6, ou un identifiant saisi à la
  main) pour toutes les fonctions d'IA, et une seconde liste pour la traduction des descriptions.
- Rien ne change tant que rien n'est choisi. « Tester » essaie la clé avec les modèles choisis.

## v1.88.0
**Onglet Damos : traduction des descriptions en français (désactivée de base)**
- Une case, réservée à l'administrateur et décochée à l'installation, autorise la traduction des descriptions par
  le service d'IA. Sans elle, rien ne part.
- **Traduire les descriptions affichées** ou **tout le Damos**, par petits lots, avec arrêt possible. Seul le texte
  des descriptions est envoyé ; une description déjà traduite n'est jamais renvoyée.
- La liste et le détail affichent la traduction, l'origine reste visible ; la recherche trouve dans les deux langues.

## v1.87.0
**Onglet Damos : favoris par prestation**
- Une carte se marque favorite pour une prestation (Stage 1, E85 / Flexfuel, Vmax off, DTC off) depuis son détail,
  ou par lot : les cartes affichées (recherche, retouchées, dossier…) se rangent d'un coup.
- Filtre **Favoris**, ★ dans la liste, et — quand le fichier vient d'une demande — les favoris de ses prestations
  proposés en un clic.
- Un favori suit le nom de la carte : il vaut pour tous les Damos qui la nomment pareil.

## v1.86.0
**Onglet Damos : rapport des retouches**
- **Rapport** : une page à imprimer ou à enregistrer en PDF — fichier, Damos, demande ou projet, notes, contrôle
  avant envoi, puis chaque carte retouchée cellule par cellule (axes, avant, après, écart, pourcentage).
- **Rapport CSV** : les mêmes retouches pour un tableur, sans limite de taille.
- Contrôle avant envoi : les octets d'un axe retouché ne sont plus comptés parmi les « octets hors des cartes »
  (ils ont leur propre point, « Axes »).

## v1.85.0
**Onglet Damos : travaux gardés**
- Un travail reporté est **gardé** (case cochée d'office sous le plan) : son ORI, son MOD, les cartes cochées et la
  façon de reporter chacune.
- En tête de *Reporter un travail existant*, la liste des travaux gardés pour le Damos : *Reporter sur ce fichier*
  refait le plan avec les mêmes cartes et les mêmes façons. Renommer, supprimer.
- *Garder comme travail*, dans le bandeau des retouches : tes retouches de l'éditeur deviennent un travail à reporter.
- Le journal du report dit quel travail a été gardé. Effacer un client efface les travaux bâtis sur ses fichiers.

## v1.84.0
**Onglet Damos : retoucher les points d'un axe**
- Un point d'axe rangé dans le fichier se clique dans l'en-tête du tableau et se retouche comme une cellule (fixer,
  ajouter, pour cent, rétablir, annuler, refaire).
- Garde-fous : l'axe doit rester croissant ; un axe partagé avec d'autres cartes demande une confirmation qui les
  nomme ; une carte à la position déduite demande la confirmation habituelle.
- Les points retouchés comptent parmi les retouches de la carte, partent dans le fichier préparé et sont relevés par
  le contrôle avant envoi.

## v1.83.0
**Onglet Damos : confort de l'éditeur**
- **Annuler / Refaire** (Ctrl+Z, Ctrl+Y, boutons) sur les cent dernières retouches, d'une carte à l'autre.
- **Coller un bloc** copié d'un tableur (Ctrl+V) à partir de la cellule choisie.
- **Interpoler** l'intérieur d'une sélection entre ses bords, en suivant les axes ; **Lisser** une sélection.
- **Graphique** : les valeurs en courbes sous le tableau, avec le tracé d'avant retouche en pointillé.
- *Rétablir la carte* s'annule comme les autres retouches.

## v1.82.0
**Onglet Damos : projets de travail**
- *Enregistrer comme projet de travail* : le fichier à modifier, ses retouches et des notes sont gardés au-delà des
  48 h, jusqu'à suppression. Nom, notes, rattachement à un dossier de l'atelier ; le lien avec la demande du
  fileservice est conservé.
- Chaque retouche faite ensuite est recopiée dans le projet. *Projets de travail* les liste ; *Ouvrir* redépose le
  fichier avec ses retouches et relance la recherche.
- Effacer un client du fileservice efface aussi les projets bâtis sur ses fichiers. Journal.
- Champs de saisie de l'onglet Damos habillés comme le reste de l'outil.

**Passerelle PC ↔ outil en ligne : « Trop de tentatives, réessaie plus tard »** *(à installer des deux côtés)*
- Cause : l'outil en ligne suspendait un quart d'heure toute connexion d'où une clé avait été refusée 20 fois, et le
  PC, qui l'interroge toutes les 5 secondes, relançait la suspension sans fin. Le vrai motif — clé refusée — restait
  caché derrière ce message.
- Outil en ligne : une clé valable passe toujours, même si une autre clé a été refusée depuis la même connexion (un
  second poste resté sur une ancienne clé ne bloque plus le bon). Le message de suspension dit la cause et quoi faire.
- PC : après une clé refusée, il cesse d'interroger l'outil en ligne et l'écrit en clair, jusqu'à ce que la clé
  change ou que tu cliques *Enregistrer et tester* ; après une suspension, il attend un quart d'heure et réessaie.

## v1.81.0
**Damos et fileservice : de la demande à l'éditeur, et la livraison en retour**
- Bouton **Éditeur Damos** dans la fiche d'une demande (onglets *Fileservice* et *En ligne*) : le fichier du client
  s'ouvre dans l'onglet Damos, le Damos qui lui correspond est désigné et choisi, les cartes sont recherchées.
- L'onglet Damos rappelle la demande d'où vient le fichier, avec *Retour à la demande*.
- **Livrer dans la demande**, une fois le fichier préparé : contrôle avant envoi refait, confirmation demandée en
  cas d'alerte ou de checksums non corrigés, note au client complétée, client prévenu comme pour toute livraison.
- Sur le PC de l'atelier, une demande de l'outil en ligne se livre par la passerelle.
- Journal : « Livraison (éditeur Damos) ».
- L'onglet Damos n'affiche plus une réponse arrivée trop tard (autre Damos choisi entre-temps).

## v1.80.0
**Onglet Damos : contrôle avant envoi**
- *Contrôler avant envoi* : axes (modifiés, ou plus croissants), valeurs en butée, écarts de plus de 50 %, changements
  de signe, cartes qui se chevauchent, positions non prouvées, octets changés hors des cartes, état des checksums.
- Chaque point sort « sans remarque », « à regarder » ou « alerte » ; tableau des cartes retouchées.
- **Résumé pour le dossier** : à copier, ou à télécharger en .txt.
- *Contrôler ce fichier* : le même contrôle pour un fichier retouché ailleurs, comparé au fichier déposé, checksums
  compris.
- La préparation du fichier retient l'état des checksums ; une retouche de plus la rend périmée. Journal.

## v1.79.0
**Onglet Damos : recaler une carte à la main**
- *Recaler cette carte à la main*, dans la fiche d'une carte : l'essayer à une adresse du fichier (valeurs lues là,
  cellules différentes du Damos encadrées, ressemblance), la décaler d'un octet, d'une cellule ou d'une ligne.
- *Proposer des places* : place supposée d'après les cartes voisines, et places du voisinage qui ressemblent le plus
  aux valeurs du Damos.
- *Fixer cette adresse* (et celles des axes si besoin) : la carte devient retouchable et exportable, pastille
  « à la main », filtre *Recalées à la main*.
- La place est retenue pour ce fichier et reprise d'office sur les fichiers du même logiciel.
- Garde-fous : alerte de chevauchement, adresse hors du fichier refusée, carte retouchée non déplaçable. Journal.

## v1.78.0
**Onglet Damos : exporter le Damos recalé en A2L**
- *Exporter le Damos recalé (A2L)* : les cartes du Damos décrites aux adresses où elles ont été retrouvées dans ton
  fichier, pour les importer dans WinOLS ou un autre éditeur. Sans fichier à modifier : le Damos seul.
- Au choix : positions dans le fichier ou adresses du calculateur ; positions déduites laissées de côté ou incluses
  (marquées « position à vérifier »). Les introuvables ne sont jamais exportées.
- Repris : type de donnée, facteur et décalage, unité, axes rangés ou fixes, masques de bits, rangement par colonnes,
  dossiers. Un axe non retrouvé est écrit en indices.
- Le bilan de l'export est affiché (cartes, axes, ce qui est laissé de côté).

## v1.77.0
**Onglet Damos : apprendre de la base de solutions (PC de l'atelier)**
- *Ce que la base de solutions apprend à ce Damos* : les fiches dont l'ORI est du calculateur du Damos sont passées
  dedans, ORI et MOD ; l'outil retient les cartes nommées que chaque travail change.
- Bilan par prestation : nombre de fiches, cartes touchées, et combien le sont dans toutes les fiches.
- Filtre **Prestation apprise** dans la liste : les cartes touchées, les plus fréquentes d'abord, avec « n / N fiches »
  et ce qu'elles y changent. Avec un fichier à modifier, c'est la liste de départ.
- *Reporter ce travail* depuis une fiche apprise : le report s'ouvre avec son ORI et son MOD.
- Seules les fiches Stage 1, E85 / Flexfuel, Vmax off et DTC off sont lues ; une fiche qui mêle une autre prestation
  est laissée de côté en entier.
- Rien de tout cela n'existe en ligne : les routes y sont fermées, la base n'y est pas lue.
- Report : l'écart est aussi proposé quand une valeur changée est tout près de zéro (un pourcentage n'y dit rien).

## v1.76.1
**Onglet Damos, report d'un travail : le pourcentage quand la carte diffère**
- Une carte qui **diffère** de l'ORI du travail reçoit désormais le **pourcentage** du travail appliqué à tes valeurs,
  et non la valeur du MOD ni son écart. Là où une cellule part de la même valeur, elle prend la valeur du MOD, exacte.
- **Façon choisie carte par carte** (dernière colonne du plan) : pourcentage, écart ou valeur du MOD. Le plan affiche
  le pourcentage du travail à côté de l'écart.
- **Cartes autour de zéro** (corrections, valeurs nulles ou de part et d'autre de zéro) : un pourcentage n'y a pas de
  sens, l'écart est proposé à la place. En pourcentage, une cellule qui part de zéro dans le travail passe en écart,
  et le nombre de ces cellules est indiqué.
- **Axes différents** entre les deux logiciels : le pourcentage (ou l'écart) du travail est relu aux points des axes
  de ton fichier, par interpolation — une cellule reçoit le changement du point de fonctionnement qu'elle représente.
  Si un axe est illisible ou non croissant, le report reste cellule à cellule et c'est indiqué.
- Nouveau cas signalé : le MOD du travail change aussi les **axes** de la carte (ils ne sont pas reportés).
- Restent non cochées d'office : toutes les cartes qui ne sont pas identiques à l'ORI du travail.

## v1.76.0
**Onglet Damos : reporter un travail existant (ORI + MOD) sur un fichier d'une autre version du logiciel**
- *Reporter un travail existant* : choisis l'ORI et le MOD d'un autre véhicule ; l'outil liste les cartes nommées que
  le MOD change, et dit pour chacune où elle en est dans ton fichier — identique à l'ORI du travail, différente (autre
  version), axes différents, position à vérifier, introuvable.
- Trois façons de reporter : **même écart**, **même pourcentage**, **valeur du MOD**. Seules les cartes identiques à
  l'ORI du travail sont cochées d'office.
- Le report s'écrit comme des retouches de l'éditeur : relecture carte par carte, annulation, fichier déposé intact.
  Reporter deux fois ne cumule pas.
- Les octets changés hors des cartes retrouvées (checksums…) ne sont pas reportés, et leur nombre est indiqué.
- Noté au journal.

## v1.75.0
**Onglet Damos : trouver le Damos d'un fichier, et comparer deux fichiers avec les noms du Damos**
- **Trouver le Damos de ce fichier** : dépose l'ORI du véhicule, l'outil classe les Damos de la bibliothèque (part des
  repères de chaque Damos retrouvés dans le fichier) et dit s'il s'agit du même logiciel ou d'une autre version.
  *Utiliser* sélectionne le Damos et lance la recherche des cartes sans renvoyer le fichier.
- **Comparer avec un autre fichier** : liste des cartes nommées dont les valeurs diffèrent entre le fichier à modifier
  et un second fichier (nombre de cellules, écart mini et maxi) ; filtre « Différentes de l'autre fichier » ; vues
  *Autre fichier* et *Écart avec l'autre fichier* sur la fiche.
- Quand le second fichier est une version retouchée du premier : nombre d'octets différents, et **adresses de ceux
  qui tombent hors des cartes retrouvées** (checksums, zones non décrites). Les cartes non retrouvées ne sont pas
  comparées, et leur nombre est indiqué.
- Les Damos importés avant cette version reçoivent leurs repères à la première utilisation.

## v1.74.0
**Onglet Damos : éditeur — retoucher les cartes directement sur le fichier à modifier**
- La fiche d'une carte retrouvée est **modifiable** : sélection d'une cellule ou d'une zone (glisser, Maj+clic), valeur
  réelle tapée puis Entrée, ou *+ Ajouter*, *± %*, *Rétablir*. Flèches et Tab pour passer d'une cellule à l'autre.
- Valeur **arrondie au pas de la carte** et **bornée** à ce que la cellule peut contenir (la page le signale).
  Entiers signés ou non, nombres à virgule, **masques de bits** (seuls les bits de la calibration changent), cartes
  rangées par lignes ou par colonnes.
- Cellules retouchées sur fond orange, valeur d'origine en bulle ; vue *Écart avec l'origine* ; filtre *Retouchées* ;
  bandeau des cartes modifiées.
- **Le fichier déposé n'est jamais modifié** : les retouches sont gardées à part et retrouvées si le même fichier est
  redéposé. *Préparer le fichier modifié* fabrique une copie à télécharger — binaire, ou HEX / S-Record sur les mêmes
  plages d'adresses que le fichier déposé.
- **Checksums** recalculés seulement si leur schéma est reconnu sans ambiguïté ; sinon mention « checksums à
  vérifier » — jamais « prêt à flasher » sans preuve.
- Carte en « position déduite » : confirmation demandée ; carte introuvable : non modifiable ; axes non modifiables.
- Ouvert à tous les techniciens ; la préparation d'un fichier retouché est notée au journal.

## v1.73.0
**Onglet Damos : import d'une description A2L avec sa mémoire, et recherche durcie pour les valeurs seules**
- **Damos au format A2L** : choisis ensemble le fichier `.a2l` et sa mémoire (`.hex`, S-Record `.s19`… ou `.bin`).
  Valeurs, courbes, cartes et blocs de valeurs ; axes communs, rangés avec la carte ou calculés ; conversions
  linéaires ; masques de bits ; nombres à virgule ; cartes rangées par lignes ou par colonnes ; dossiers = fonctions du
  logiciel. Ce qui n'est pas repris (textes, pointeurs, 64 bits, conversions non linéaires) est compté et affiché.
- Avec un `.bin`, l'adresse de son premier octet est déduite (0, ou le début d'une zone de mémoire de l'A2L). Une
  mémoire où les axes des cartes ne se lisent pas est **refusée** : ce n'est pas le fichier du même logiciel.
- **Fichier à modifier en `.hex` ou S-Record** accepté : il est mis à plat et ses adresses sont celles du calculateur.
- Damos A2L : les adresses affichées et cherchées sont celles du calculateur.
- **Valeurs seules** : elles pouvaient être données « identique » à une mauvaise adresse au bord d'un bloc déplacé
  (l'octet qui suit le bloc voisin leur ressemble une fois sur deux) ou sur un sosie dans un tableau de structures.
  Elles ne sont plus affirmées que si le fichier est identique au Damos des deux côtés jusqu'à du contenu
  reconnaissable, et si cet entourage est unique dans le voisinage ; sinon « position déduite » (à vérifier) ou
  introuvable. Une valeur dans une zone vide d'un bloc resté identique est maintenant retrouvée.
- Les analyses gardées sont refaites avec ces règles au prochain dépôt du fichier.
- Recherche bornée sur les très gros Damos (50 000 cartes).

## v1.72.4
**Onglet Damos : les projets WinOLS au format 503 s'importent (Bosch EDC17…)**
- Un projet récent répondait « format non reconnu » : WinOLS y écrit des enregistrements plus longs, précédés d'un
  commentaire, avec des libellés sur les points d'axes. Le lecteur reconnaît maintenant les deux structures (formats
  479 et 503) et les distingue tout seul.
- **Valeurs à virgule** (cellules de 32 bits en nombres flottants) lues et affichées comme telles.
- Second type de carte de WinOLS (type 5) pris en charge ; une carte d'un type ou d'un rangement inconnu est **ignorée
  et comptée**, sans arrêter la lecture.
- Les **cartes potentielles** (trouvées par WinOLS, sans nom) sont laissées de côté et comptées.
- Sous le nom du Damos : nombre de cartes potentielles ou inconnues ignorées, et avertissement si la lecture s'est
  arrêtée avant la fin de la liste annoncée par le projet.
- L'ordre des octets suit ce que le projet note quand il n'y a pas assez d'axes pour le vérifier.
- Listes de gros Damos (50 000 cartes) envoyées compressées : 1 Mo au lieu de 9.

## v1.72.3
**Onglet Damos : le début d'adresse est reconnu dès les premiers chiffres**
- `736`, `73` ou `f36` listent déjà les cartes dont l'adresse commence ainsi (la 1.72.2 attendait 4 chiffres : `736`
  répondait « Aucune carte ne correspond »). Seules des lettres sans chiffre (`add`, `fac`) restent un mot jusqu'à 4.
- Les résultats trouvés par le texte passent avant ceux trouvés par l'adresse ; ces derniers sont rangés dans l'ordre
  des adresses, celles du Damos d'abord, puis celles du fichier à modifier.

## v1.72.2
**Onglet Damos : recherche par début d'adresse**
- Taper le **début d'une adresse** suffit (à partir de 4 chiffres, ou moins après `0x`) : `f362` liste toutes les
  cartes dont l'adresse commence ainsi, dans l'écriture de WinOLS comme en position dans le fichier, côté Damos et côté
  fichier à modifier. Avant, seule une adresse entière était reconnue : `f362` répondait « Aucune carte ne correspond ».

## v1.72.1
**Onglet Damos : la recherche trouve aussi les valeurs seules, les adresses de WinOLS et les mots mal orthographiés**
- **La liste montre tout de base** (cartes, courbes et valeurs seules). Avant, le filtre « Cartes et courbes » était
  actif d'office : une valeur seule comme `AFSTECHIO` (Stoichiometric A/F Ratio) restait cachée, sans que rien ne le dise.
- Quand un filtre (type, résultat, dossier) cache des résultats, la page indique combien et propose **Tout afficher**.
- **Recherche par adresse** : celle affichée par WinOLS (`F362F0`), la position dans le fichier (`0x7362F0`) ou
  l'adresse dans le fichier à modifier ; une adresse au milieu d'une carte la trouve aussi.
- **Adresses comme dans WinOLS** : l'adresse de base du projet est lue à l'import (ex. `+0x800000`) ; une case affiche
  la liste ainsi, la fiche d'une carte donne les deux formes, et l'export CSV gagne deux colonnes. Un Damos importé avec
  la 1.72.0 doit être **réimporté** pour en profiter (la recherche par adresse, elle, marche déjà).
- **Orthographe approchante** : un mot à une faute près est retrouvé (deux pour un mot long) et marqué **≈** — le Damos
  de la Giulia écrit par exemple « Stoichometric ». La recherche ignore aussi les accents.
- **Une carte rangée dans plusieurs dossiers** du projet n'apparaît plus qu'une fois (ses dossiers sont listés sur sa
  fiche) ; les compteurs ne la comptent plus en double.
- Dossiers sans description : le nom seul est affiché (« EPMI » au lieu de « EPMI: "<void>" »).

## v1.72.0
**Nouvel onglet Damos : retrouver les cartes d'un projet WinOLS dans le fichier à modifier**
- **Import d'un projet .ols** (administrateur) : cartes, courbes et valeurs seules avec nom, description, dossier, unité,
  facteur, décalage, taille et signe des cellules, axes (dans le binaire ou à valeurs fixes) et binaire d'origine.
  L'ordre des octets est déduit des axes. Le projet .ols n'est pas conservé.
- **Recherche des cartes dans un autre fichier du même calculateur**, y compris d'une autre version de logiciel :
  chaque carte reçoit son adresse dans ton fichier et un résultat — *identique*, *valeurs différentes*, *position
  déduite* (à vérifier) ou *introuvable* — avec une note de confiance.
- **Recherche par nom ou description**, filtres par type, résultat et dossier ; fiche de chaque carte avec ses valeurs
  réelles (fichier, Damos, écart), ses axes et ses adresses ; copie du tableau ; export CSV de toutes les adresses.
- Le Damos se parcourt aussi seul, sans fichier à modifier.
- Le fichier déposé est gardé 48 h. **En ligne, l'onglet est désactivé de base** ; un administrateur l'active dans
  l'onglet (case « Autoriser les Damos sur ce site en ligne »). Sur le PC de l'atelier, il est toujours disponible.
- Import, suppression et réglage sont réservés aux administrateurs et notés au journal ; la recherche est ouverte à tous
  les techniciens.

**Limites connues**
- Lecture établie sur des projets « OLS 5.0 » ; un projet d'une structure différente est refusé avec un message.
- L'onglet situe les cartes, il ne modifie pas le fichier.

## v1.71.0
**Prestations : noms modifiables et ajout de tes propres prestations** (Fileservice → Tarifs des prestations)
- **Renommer** : le nom et la description de chaque prestation et service se modifient dans la liste, comme les prix ;
  le nom des packs, des garanties et des modes de retour aussi. Le nom d'origine reste visible en survolant le champ.
- **Ajouter** : « ＋ Ajouter une prestation » — pour un type de véhicule ou pour tous, avec nom, description, prix,
  prix « ouverture au siège » (facultatif) et, si elle correspond à un type de la bibliothèque, la livraison en un clic.
  Elle est proposée aussitôt aux clients, dans l'espace client comme par l'API. 40 prestations ajoutées au plus.
- **Supprimer** une prestation ajoutée : bouton sur sa ligne. Celles d'origine ne se suppriment pas, elles se retirent de
  l'offre en les décochant, comme avant.
- Les demandes déjà passées gardent le nom et le prix du jour de la commande, même après un renommage ou une suppression.
- Deux prestations d'une même liste ne peuvent pas porter le même nom. « Revenir aux prix d'origine » ne touche plus
  qu'aux prix et aux retraits : les noms modifiés et les prestations ajoutées sont conservés.
- Les noms saisis ici ne sont pas traduits : un client en anglais les voit tels que tu les as écrits.

**Sous le capot**
- Calcul du tarif : la recherche de la combinaison de packs ne porte plus que sur les prestations qui entrent dans un
  pack ; le résultat est identique (vérifié contre l'ancien calcul) et reste immédiat avec un long catalogue.

## v1.70.0
**Mot de passe d'un client modifiable depuis l'outil atelier**
- Onglet **Clients** → fiche du client → **Changer le mot de passe du client** : saisis le nouveau mot de passe ou
  clique **Générer** (16 caractères faciles à dicter), puis Enregistrer. Fonctionne pour le titulaire et pour chaque
  utilisateur rattaché au compte. Utile quand le client est au téléphone ou ne reçoit pas l'e-mail d'invitation.
- Réservé aux **administrateurs** de l'atelier ; l'action est notée au journal (qui, quel compte — jamais le mot de passe).
- Le mot de passe n'est pas envoyé par e-mail : tu le transmets toi-même. Si les e-mails sont réglés, la personne
  reçoit seulement un message l'informant du changement. Les liens « mot de passe oublié » en cours sont annulés.
- Le client peut ensuite le changer lui-même dans Paramètres.

## v1.69.1
**Remise en état de l'installation en ligne** (constats faits sur les données du serveur au 30/11)
- **Tâches planifiées absentes : ça se voit enfin.** En ligne, si la tâche cron de l'hébergeur ne tourne pas (jamais
  lancée, ou arrêtée depuis plus de 3 h), l'outil atelier affiche un **bandeau rouge sur tous les onglets** et
  « État du service » le dit en clair : sans elle il n'y a ni sauvegarde quotidienne, ni relance, ni alerte.
- **`python outils_prod.py cron`** affiche la ligne exacte à coller dans cPanel → Tâches Cron (vrais chemins du compte
  et de l'environnement Python). Le résultat de chaque passage est gardé dans `data/taches.log`.
- **Adresse publique contrôlée** : les tâches planifiées vérifient chaque heure que l'adresse publique affiche bien
  l'espace client. Si c'est l'outil atelier qui répond (application Python du sous-domaine mal réglée), c'est un
  problème signalé (bandeau, État du service, e-mail d'alerte). `python outils_prod.py verifier` fait le même contrôle
  tout de suite. Adresse à renseigner dans Clients → E-mails.
- **PC atelier silencieux** : après 4 jours sans connexion du PC, « État du service » rappelle de quand date la
  bibliothèque en ligne.
- **Relances** : sans adresse publique ou sans e-mail réglé, elles ne partent plus avec un lien « /credits » inutilisable
  et ne sont plus notées comme faites ; elles partiront au premier passage une fois les réglages enregistrés.

**Correction**
- Chaque envoi de la bibliothèque par le PC laissait deux fichiers `solutions-passerelle-….db-wal / -shm` dans `data/`
  du serveur. Ils ne sont plus créés ; les restes sont effacés au prochain envoi ou au prochain passage des tâches.

## v1.69.0
**Détection : engins de TP** (vérifiée sur de vrais fichiers Liebherr R914 et Yanmar SV100)
- Un nom de fichier qui cite deux modèles (« …EDC17CV54…BOSCH_EDC17CV52… ») : le modèle lu dans le fichier fait foi
  et est confirmé dès qu'il figure dans le nom (Liebherr : EDC17CV52, moteur Deutz).
- Références **Yanmar** (129E30-7401400…) reconnues ; le numéro de logiciel Bosch reste l'identifiant prioritaire.

## v1.68.0
**Détection des calculateurs agricoles** (vérifiée sur de vrais fichiers Claas, John Deere, Kubota)
- **Bosch MD1** : « MD1CE101_C1 » dans le bloc d'identification → MD1CE101 (C1 = variante) ; confirmé avec le nom.
  Référence **CNH / FPT** (580…) reconnue.
- **John Deere** (tracteurs Deere, Claas Arion à moteur Deere) : logiciel **SW…** (identifiant retenu), références
  **RE……**, moteur (4045HL555, 4045HRT90…) ; plateforme **PHOENIX L14 / L23…** lue dans le nom du dossier.
- **Denso** (Kubota…) : numéro de logiciel placé avant « Copr.DENSO » retenu comme identifiant ; la liste des
  processeurs gérés par le chargeur n'est plus prise pour une référence.

## v1.67.0
**Détection du calculateur vérifiée sur de vrais fichiers** (Smart ME17.9.20, Peugeot 308 VD56.1, Peugeot 2008 VD46.1)
- **Bosch** : lecture du bloc d'identification (« 39/1/ME17_9_20/15/… », « 34/1/EDC17C46/3/… ») — modèle exact ;
  la ligne socle « ME(D)/EDC17 SB… » présente dans tous les Bosch TriCore ne fait plus croire à un EDC17.
  Numéro 10SW… : « Logiciel Bosch » (et non « Deutz »).
- **Valeo** : identifiant logiciel « VX56_L_29_07-6M » lu → calculateur VD56 et version logicielle comme identifiant ;
  le nom du dossier précise la version (VD56.1) et confirme la détection.
- Fini les faux modèles tirés de 3 octets de code (« ME9 » sur un Valeo) : un nom de calculateur doit faire partie d'un
  vrai texte.
- Fini les identifiants absurdes (« 2dXRMHD », « tH4FyG », fragments de tables) : seules les références sûres sont
  retenues ; à défaut, le champ reste vide plutôt que faux.

## v1.66.0
**Meilleure détection du modèle de calculateur**
- Nouvelles familles reconnues (dans le fichier et dans les noms de dossiers) : **Valeo VD46.x / VD56.x** (PSA essence),
  **Delphi MT20…MT92** (auparavant attribués à tort à Marelli) et DDCR, **Bosch ME17.9.x** (n'est plus tronqué),
  **Marelli 8GMF/8GMK/8GMW**, **Caterpillar/Perkins A4E2 / A5E2**, **Cummins CM2150 à CM2450 et CM850/870/871**,
  **Siemens SIRIUS 32/34** et **PPD1.x**, **Continental SID807EVO**.
- Nouvelles références : PSA (96…80 / 98…80), Renault (237…R, 8200…), Ford (…-12A650-…), Delphi (28……),
  Bosch essence 0261S….; signatures VALEO et CATERPILLAR / PERKINS.
- Un mot seul (ex. « Perkins ») n'est plus pris pour un identifiant de calculateur.
- **Plateforme reprise de la bibliothèque** quand le fichier ne la contient pas : celle de la fiche identique ou très
  proche (binaire ≥ 85 %), affichée « d'après la bibliothèque » (Recherche, demandes du fileservice) et proposée à
  l'enregistrement. Le verdict donné au client reste fondé sur ce qui est lu dans le fichier.

## v1.65.0
**Rapide avec des dizaines de milliers de fiches** (mesuré sur une base de 30 000 fiches)
- Reconnaissance d'un calculateur (espace client, Recherche, Auto-patch) : **≈ 0,2 s au lieu de 1 s** — la base est
  gardée en mémoire tant qu'elle ne change pas (signatures compactes, ~55 Mo pour 30 000 fiches), comparaison des
  tailles une fois par taille.
- Liste des Solutions : chargée **5× plus vite** (plus de vérification du disque pour l'affichage) et affichée par pages
  de 200 (« Afficher 200 de plus ») ; recherche **à plusieurs mots**, dans n'importe quel ordre.
- Cartes 2D → « Solution de la base » : recherche au lieu d'une liste déroulante de toutes les fiches.

**Correction**
- « database is locked » possible au lancement d'un import complet sur une base neuve (la progression lisait la base
  pendant sa création) : passage en mode WAL tolérant, base créée avant le démarrage de l'import.

## v1.64.0
**Import de toute la bibliothèque (des dizaines de milliers de fichiers)**
- Onglet Importer → **Importer toute la bibliothèque** : l'import tourne en tâche de fond sur le PC (la page peut être
  fermée) et **reprend là où il s'était arrêté** (bouton Arrêter, outil fermé, PC éteint).
- Les couples original / solution déjà en base sont reconnus par leur chemin **sans relire le fichier** ; les doublons
  (même contenu, même type) sont écartés ; rien n'est copié.
- Progression en direct : dossiers, couples traités, ajoutés, déjà en base, doublons, erreurs, vitesse et **temps
  restant** ; liste des dossiers en erreur. Compteur « Base » mis à jour pendant l'import.

## v1.63.0
**Auto-patch utilisable avec une grande bibliothèque**
- Le choix de la solution n'est plus une liste déroulante de toutes les fiches : dès que le fichier client est choisi,
  les **solutions compatibles** s'affichent (stock identique, même stock, score), et une **recherche** (véhicule, ECU,
  plateforme, type, mots-clés combinables) trouve les autres. Entrée pour prendre la première ; analyse lancée au choix.
- Seules les fiches **avec un fichier solution** sont proposées (les lectures d'origine seules ne patchent rien) ;
  « Trouver automatiquement » les écarte aussi.
- Fichier d'origine introuvable : le chemin attendu est affiché (OneDrive pas synchronisé, dossier déplacé…) ; sur l'outil
  en ligne, message clair (l'Auto-patch se fait sur le PC).

## v1.62.0
**Plus de double des fichiers de la bibliothèque**
- Par défaut, les imports ne copient plus les fichiers dans `data/files/` : les fiches pointent directement vers les
  fichiers d'origine (OneDrive). Option « Copier les fichiers dans l'application » (Tableau de bord → Copies des
  fichiers) pour qui veut une copie de sécurité.
- **Libérer l'espace** : pour les fiches déjà copiées, l'original est retrouvé dans le dossier CARTOS (même taille,
  même nom en priorité, contenu identique vérifié par SHA-256), la fiche y est reliée et la copie supprimée.
  Aperçu d'abord ; base sauvegardée avant ; copie gardée si l'original est introuvable.

## v1.61.0
**Nouvelles prestations** (prix de départ, réglables dans Fileservice → Tarifs des prestations)
- Véhicule léger : **Stage 2** (pièces modifiées, FAP / catalyseur / EGR conservés) 89 cr., **Boîte automatique (TCU)**
  59 cr., **Pop & Bang** 39 cr., **Launch control** 39 cr., **Rupteur (hardcut)** 29 cr.
- Moto / Quad : **Pop & Bang – Moto** 29 cr.
- Packs : **E85 + Start & Stop** et **E85 + Speed limit** 79 cr. (109 cr. avec ouverture au siège),
  **Stage 1 + Pop & Bang** 89 cr.
- Traductions anglaises de l'espace client.

## v1.60.0
**Tarifs réglables depuis l'outil atelier** (administrateurs) : Fileservice → **Tarifs des prestations**.
- Prix de chaque prestation (et prix « ouverture au siège »), des services, des packs, des garanties, des frais de
  retour et des packs de crédits (prix en € et crédits offerts).
- Une prestation peut être **retirée de l'offre** (case décochée) puis remise d'un clic ; bouton « Revenir aux prix
  d'origine ». Appliqué aussitôt à l'espace client et à l'API revendeurs ; les demandes déjà payées gardent leur prix.
- Modifications tracées dans le journal (« Tarifs modifiés »). La création de prestations reste dans le catalogue du logiciel.

**Corrections**
- En-tête de l'outil en ligne : « en ligne · fichiers sur le PC » au lieu de « local · hors-ligne ».

## v1.59.0
**Bibliothèque consultable depuis l'outil en ligne (fichiers toujours sur le PC)**
- Le PC atelier **envoie sa liste de solutions** (la base `.db`, jamais les fichiers) à l'outil en ligne à chaque
  changement : onglets Solutions et Recherche à jour sans import manuel. Bouton *Envoyer la liste maintenant*.
- **Fichier d'une fiche à la demande** : en ligne, « ⬇ Solution » demande le fichier au PC ; le PC (Carto Matcher ouvert)
  l'envoie en quelques secondes, le serveur le garde le temps du téléchargement puis l'**efface** (10 minutes au plus).
  Seul le technicien qui l'a demandé peut le télécharger ; demandes et envois tracés dans le journal.
- Carte « Passerelle PC atelier » : poste **en ligne / hors ligne**, date et taille de la dernière liste reçue.
- Sur le PC, deux options (cochées par défaut) : envoi de la liste, envoi des fichiers demandés. Décochées, rien ne part.

## v1.58.0
**Passerelle PC atelier** : la bibliothèque de solutions et ses fichiers .bin (OneDrive…) restent sur le PC.
- Outil en ligne → Fileservice → **Passerelle PC atelier** : clés de connexion des postes (créées par un administrateur,
  empreinte seule gardée, révocables, dernière connexion affichée).
- Carto Matcher du PC → onglet **En ligne** : demandes du fileservice en ligne, **« Préparer et livrer »** avec la
  bibliothèque du PC, téléchargement de l'original, livraison d'un fichier préparé à la main (Auto-patch, Cartes 2D).
  Seul le fichier modifié part sur le serveur ; connexion sortante en HTTPS, aucun port à ouvrir.
- Option **livraison automatique depuis le PC** : toutes les minutes, les nouvelles demandes « propres » sont livrées.
- Alerte sonore / notification sur le PC à chaque nouvelle demande en ligne ; livraisons tracées dans le journal
  (« PC · nom du poste »).

**Corrections**
- Fenêtres de l'outil : croix de fermeture, touche Échap, clic à côté.
- Points d'entrée `wsgi_portail.py` / `wsgi_atelier.py` (le `passenger_wsgi.py` réécrit par cPanel ne boucle plus) ;
  `deploy/atelier/requirements.txt` pour le bouton *Run Pip Install* ; `python outils_prod.py droits`.

## v1.57.0
**Application mobile (PWA) et notifications**
- L'espace client s'**installe comme une application** (Android, iPhone, ordinateur) : icône E85, plein écran,
  page d'attente hors connexion.
- **Notifications push** gratuites (Web Push, chiffrement RFC 8291) : fichier prêt, message ou précision demandée
  par l'atelier, refus. Activation par appareil dans Paramètres, notification de test, abonnements expirés nettoyés,
  utilisateurs rattachés désactivés exclus. Envoyées en même temps que les e-mails et SMS.

**Mise à jour du logiciel** (outil atelier, administrateurs)
- Recherche de la dernière release GitHub et **installation d'un clic** : empreinte SHA-256 vérifiée, contrôle de
  l'archive, dépendances installées dans les environnements Python des deux applications, essai de démarrage,
  sauvegarde du code, redémarrage automatique chez l'hébergeur (Passenger).
- **Retour à la version précédente**, installation depuis un **fichier .zip**, mode **Git** (passage sur l'étiquette).
- Option **installation automatique la nuit** ; sinon e-mail à l'atelier quand une version sort. Mot de passe
  redemandé pour installer ; journal des mises à jour.
- Les releases publient désormais l'empreinte `carto_matcher_vX.Y.Z.zip.sha256`.

**Corrections**
- Numéro de version transmis aux pages de l'espace client (les navigateurs rechargent le thème après une mise à jour).
- L'attribut `hidden` l'emporte toujours sur le style des boutons.

## v1.56.0
Mise en production et nouvelles fonctions clients / atelier.

**Mise en production**
- **Hébergement O2switch** : points d'entrée `passenger_wsgi.py` (espace client) et
  `deploy/atelier/passenger_wsgi.py` (outil atelier), guide **DEPLOIEMENT_O2SWITCH.md**,
  `outils_prod.py` (premier administrateur, tâches cron, état, vérification). En production
  (`CARTO_PROD=1`), l'outil atelier n'a jamais d'accès libre.
- **Double authentification** des comptes atelier (TOTP, QR code, 8 codes de secours, anti-rejeu),
  obligatoire sur option ; un administrateur peut la retirer d'un compte (téléphone perdu).
- **Sauvegarde externe** quotidienne par FTPS ou e-mail, avec test depuis les réglages.
- **État du service** dans l'outil + page `/sante` pour une surveillance externe ; **alerte e-mail** à
  l'atelier quand un problème apparaît ; les e-mails clients qui ne partent pas sont signalés.

**Clients**
- **Option express** (supplément en crédits réglé par l'atelier) : en tête de file, remboursée en cas de refus.
- **Fichiers complémentaires** (jusqu'à 4 par demande), sur le site et par l'API.
- **Utilisateurs rattachés** à un compte : techniciens du garage avec leur propre connexion et le même
  solde, achat de crédits sur autorisation, demandes signées.
- **Alertes SMS** (Brevo ou Twilio) : fichier prêt, précision demandée.
- **Récapitulatif PDF** de chaque demande.
- Espace client **entièrement traduit** en anglais (messages, erreurs, API revendeur, horaires, pages légales).

**Atelier**
- **Statistiques** : CA HT, demandes, délai de livraison par mois, prestations et clients les plus actifs.
- **Réponses types** à insérer dans la conversation, avec champs remplis automatiquement.

## v1.55.1
- **Création manuelle d'un compte client** (onglet Clients → « ＋ Nouveau client ») : compte actif
  immédiatement, niveau, langue et crédits d'ouverture au choix. Le client reçoit une **invitation par
  e-mail** (lien valable 7 jours pour choisir son mot de passe), ou l'atelier fixe le mot de passe lui-même.
  Bouton « Renvoyer l'invitation » sur chaque client. Sans e-mail configuré, le lien est affiché pour être
  transmis à la main. Crédits d'ouverture réservés aux administrateurs ; création tracée dans le journal.
- **Clients étrangers** : le SIRET n'est exigé (et vérifié) que pour un client en France ; ailleurs, un
  numéro d'entreprise libre est accepté (inscription et création manuelle).

## v1.55.0
Productivité de l'atelier et développement commercial.

**Atelier**
- **Livraison en un clic** (« ⚡ Livrer en un clic » sur chaque demande) : le fichier est préparé depuis
  la bibliothèque et livré quand chaque prestation a une fiche de même stock, qu'aucune fiche n'ajoute
  de prestation non commandée, que le patch est « propre » et les checksums prêts (pas de RSA).
  Sinon, la raison est affichée et la demande se traite à la main. Option **livraison automatique
  dès la réception** (désactivée par défaut).
- **Alertes en direct** : son, notification Windows, compteurs d'onglets et titre de page à chaque
  nouveau fichier, message client ou inscription (vérification toutes les 20 s).
- **Comptes atelier** : un identifiant par technicien (administrateur / technicien), signature
  automatique des messages, actions sensibles (crédits, factures, suppressions, réglages) réservées
  aux administrateurs, **journal des actions** consultable. Sans compte créé, l'outil fonctionne
  comme avant.

**Commercial**
- **Remises par niveau de client** (Standard, Partenaire, VIP… réglables) appliquées côté serveur sur
  les prestations, affichées au client.
- **Relances automatiques** : solde bas, fichier prêt non téléchargé (une fois par événement).
- **API revendeurs** (`/api/v1`) : clés générées par le client, catalogue, devis, envoi de fichier,
  suivi, téléchargement, messages ; activée par l'atelier, documentée dans l'espace client.
- **Espace client en anglais** : sélecteur FR / EN, langue mémorisée, e-mails envoyés dans la langue
  du client. Les pages légales restent dans la langue saisie par l'atelier.

## v1.54.1
- **L'espace client est à la racine du portail** : `https://portail.ton-domaine.fr/` ouvre directement
  la connexion / le tableau de bord (fini le `/espace`). Les anciens liens `/espace/…` (e-mails déjà
  envoyés, favoris) redirigent automatiquement ; l'ancienne adresse du webhook Stripe reste acceptée.
- L'ancienne page de vérification anonyme d'un fichier reste disponible sur `/verifier`.
- Le verrou optionnel du portail ne bloque plus l'espace client (qui a ses propres comptes).
- Outil interne : le lien « voir la page » des pages légales ouvre bien le portail.

## v1.54.0
Mise en conformité et exploitation du fileservice.

- **Pages légales** : CGV, mentions légales, politique de confidentialité, publiques sur
  `/espace/legal/…`, liées depuis l'inscription et le menu. Modèles pré-remplis avec l'identité
  légale, modifiables dans Fileservice → Réglages (à faire relire par un juriste).
- **Sauvegardes** de `data/fileservice.db` au démarrage du portail puis chaque jour (copie à chaud
  SQLite, 30 gardées dans `data/backups/`), bouton « Sauvegarder maintenant ».
- **Comptabilité** : synthèse mensuelle (factures, CA HT/TVA/TTC, crédits vendus et consommés,
  crédits en circulation) et **export CSV des factures** pour le comptable (Excel : « ; » et virgule).
- **RGPD** : le client télécharge ses données (Paramètres) ; l'atelier peut supprimer un compte
  (données personnelles et fichiers effacés, factures conservées 10 ans).
- **Sécurité** : l'outil interne refuse les écritures venant d'un autre site (une page piégée ne peut
  plus livrer un fichier ou créditer un client) ; en-têtes d'e-mail nettoyés.

## v1.53.0
Fileservice complet : espace client, traitement atelier, paiement et factures.

**Espace client** (`/espace` sur le portail, port 5001), aux couleurs E85-FRANCE (thème sombre / clair, mobile) :
- **Comptes pro** : inscription (SIRET vérifié, TVA, adresse), validation par l'atelier, connexion,
  « rester connecté », mot de passe oublié par e-mail, paramètres (coordonnées, mot de passe).
- **Envoi de fichier** : type de véhicule, véhicule, lecture, prestations du catalogue avec **tarif pack
  automatique**, ouverture au siège + retour du boîtier, Garantie Sérénité. Le prix est recalculé par le
  serveur ; crédits débités à l'envoi, dans la même transaction que la demande.
- **Suivi** : statuts (reçu, en traitement, info requise, prêt, refusé), étapes datées, versions livrées,
  **conversation avec pièces jointes**, révision gratuite 30 jours, remboursement automatique en cas de refus.
- **Crédits** : packs à 2,50 € HT/crédit avec bonus, prix **HT et TTC**, historique des mouvements.
- **Paiement en ligne Stripe** (optionnel) : Checkout, webhook signé, crédit idempotent, montant vérifié.
- **Factures** numérotées FA-AAAA-NNNN, identité vendeur/client figée, TVA 20 % ou **autoliquidation UE**,
  mentions légales, imprimables en PDF.
- **Support** : FAQ, contact, horaires d'ouverture et état ouvert / fermé.

**Outil interne** :
- Onglet **Fileservice** : file des demandes, détail, calculateur détecté et verdict bibliothèque,
  **Analyser**, **Auto-patch** direct, messages (avec « info requise »), **livraison** du fichier modifié,
  refus avec remboursement ; réglages (identité légale, horaires, clés Stripe).
- Onglet **Clients** : validation, blocage, niveau, crédits, **facture pour paiement hors ligne**
  (virement, chèque…), réglages SMTP O2switch avec test.
- E-mails automatiques : inscription, activation, info requise, fichier prêt, refus, facture ;
  notifications atelier (nouvelle inscription, nouveau fichier, message client, révision).
- Correctifs : la vue Recherche restait affichée sous les autres onglets ; la barre d'onglets passe
  à la ligne au lieu de déborder.

Sécurité : CSRF sur tous les formulaires, blocage après 5 échecs de connexion, aucun client ne peut
voir les fichiers d'un autre, fichiers rangés hors de la racine web avec contrôle des chemins, clés
(SMTP, Stripe) jamais renvoyées au navigateur.

## v1.52.0
File inbox, livré, cartes multi-SOL.

- Demandes : file **À packer** + bouton **Packer** / **Packer le suivant** (combo + ZIP + traité).
- Après un pack : proposer **Livré** sur le dossier et ouvrir le dossier de livraison.
- Cartes 2D multi-SOL : original + chaque presta sur la même grille.

## v1.51.0
Portail commande + garde-fou calibre + historique stock.

- Portail : cases à cocher sur les prestas, bouton **Commander**. La demande inbox porte les prestas voulues.
- Inbox : **Valider le combo** ouvre l'auto-patch déjà filtré sur cette commande.
- Combiner deux stocks / deux calibres → refusé (`stocks_melanges`), sauf `force_mix`.
- Recherche : bandeau **Déjà livré sur ce stock** (jobs / packs précédents).

## v1.50.0
Pack de sortie atelier.

- Bouton **Pack de sortie (ZIP)** : BIN + rapport TXT + rapport HTML.
- Nommage `AA-123-BB_E85_Stage1_FAP.bin` (immat, sinon 8 derniers du VIN, sinon nom du dump).
- Si un dossier client est rattaché : fichiers dans `data/dossiers/000123/livraisons/AAAAMMJJ-HHMMSS/`.
- Sinon : `data/livraisons/…`.
- Job atelier noté avec le chemin du pack. « Prêt à flasher » seulement si checksum clair, pas de RSA, pas de conflit.

## v1.49.0
Bloc E — auto-patch multi-prestas (le « 1-2-3 » NuoVolta).

- **Combiner** plusieurs fiches du même stock (Stage 1 + FAP + E85…) en un seul BIN.
- Cases à cocher sur les résultats de recherche + bouton **Combiner et auto-patch**.
- Conflit = même octet, deux valeurs différentes → octet **non écrit**, le reste passe.
- Recouvrement identique (même valeur) = pas un conflit.
- Routes `/patch/analyze_multi` et `/patch/apply_multi` (`ids=1,2,3`).
- RSA / « prêt à flasher » inchangés.

## v1.48.0
Bloc D (début) — dossier client.

- **Dossier véhicule** : client, téléphone, email, garage partenaire,
  immat (SIV `AA-123-BB` / FNI `1234 AB 31`), VIN, calculateur, prestations
  (puces Stage / FAP / EGR / SCR / E85…), notes, statut (ouvert → en cours
  → livré → archivé).
- **Dump archivé** dans le dossier (copie locale). Analyse (Recherche) et
  Auto-patch depuis la fiche, sans re-déposer le fichier.
- **Portail** : nom, immat, VIN en plus du véhicule / email / tél. Bouton
  **Dossier** sur une demande → fiche préremplie + dump copié.
- **Recherche / Auto-patch** : « Ouvrir un dossier client ». Un patch généré
  se rattache au dossier choisi (presta ajoutée, statut *en cours*).
- Les anciens patchs sans dossier restent listés en « non rattachés ».

## v1.47.0
Bloc C (1.45–1.47) — zones nommées, cartes 2D physiques, checksums honnêtes.

- **Zones nommées** (Auto-patch) : FAP/DPF, EGR, AdBlue/SCR, DTC, Stage
  (couple / limiteur), E85. Une fiche `Stage 1 + FAP` étiquette la table
  mise à 0 comme FAP, pas comme Stage. Puces couleur dans le rapport.
- **RSA / CSA** : un bloc PKCS#1 (`00 01 FF…FF 00`) est détecté, **jamais
  patché**, et le fichier n'est **jamais** dit « prêt à flasher » — même si
  les checksums additifs sont justes. Passe par WinOLS.
- **Cartes 2D** : facteur Z + offset + unité (affichage physique, pas de
  Damos). Export **CSV** de la carte courante, ou de toutes les cartes Δ
  (original / solution / delta, séparateur `;` Excel FR).
- **Checksums étendus** (seulement si le schéma est *clair*, ≥ 70 % des
  blocs) : additif Bosch en fin **ou en tête** de bloc (256 o → 32 Ko),
  CRC-16 CCITT et IBM. MD1/MG1 restent additifs ; la RSA bloque le flash.

## v1.44.0
Bloc B (1.41–1.44) — matching métier.

- **Recherche par presta** : les types composés (`Stage 1 + FAP + SCR`) sont
  des atomes. Un dump `…FAP_off.bin` fait remonter le FAP avant le Stage 1.
  Puces de filtre au-dessus des résultats.
- **Même stock / même calibration** : toutes les cartos de ce véhicule
  ressortent (Stage 1 **et** FAP **et** E85), plus seulement la première.
- **Portail** : devis multi-lignes (Stage 1, FAP, AdBlue séparés), tarif
  + délai. Alias `DPF off` = `DPF/FAP off`. « Origine » n'est plus une offre
  s'il y a une vraie presta.
- Familles chemin / binaire : **CPEGD (Kefico)**, **BEM (Hitachi)**,
  **E6T / 8GM (Marelli)**, ACDelco, Cummins.

## v1.40.0
Bloc A (1.38–1.40) — la base devient utilisable une fois CARTOS pointé.

- **File atelier** (Tableau de bord) : lots de 12 fiches, on reprend si ça
  s'arrête. Pour chaque BIN trouvé : copie dans `data/files/`, empreinte
  MinHash v2, version ECU / plateforme / fabricant lus dans le fichier
  (Bosch 10 chiffres, Denso `xxxxx-xxxxx`… — pas un numéro générique).
  Les champs déjà remplis ne sont pas écrasés.
- **Nettoyer** : aperçu puis application. Supprime les `.cache` / merdasse
  (suspects), fusionne les vrais doublons (même binaire + même type, on
  garde la fiche la plus complète), rattache une solution orpheline si le
  dossier de l'original contient un autre BIN.
- Après **Appliquer** sur le dossier CARTOS, propose de lancer la file.

## v1.37.0
- **E85 / Flexfuel** : un fichier `E85France-…` ou `23%` dans le *nom* est une
  vraie presta (dossier REFERENCE, voitures). Le tampon `E85France` sur un
  FAP/EGR/SCR (poids lourds) n'ajoute plus Flexfuel. Le dossier OneDrive
  « E85 » reste ignoré.
- **Pointer le dossier CARTOS** (Tableau de bord) : réécrit
  `D:\OneDrive E85\OneDrive\CARTOS\…` vers le dossier de *cette* machine.
  Tester d'abord (compte les BIN trouvés), puis Appliquer — la base est
  sauvegardée. Auto-patch et Cartes 2D retrouvent alors les fichiers.
- Plateformes chemin : CM2150 / CM2350 (Cummins), A6E11, BEM, CPEGD.

## v1.36.0
- **Relire les fiches** (onglet Solutions) : type, plateforme, fabricant et
  libellé sont relus depuis les chemins (dossier OneDrive + nom du fichier
  solution). Les champs déjà remplis ne sont pas écrasés.
- **Claas Jaguar ≠ Jaguar voiture** : une marque agri/PL dans le chemin gagne.
- **Plateformes-bruit** (`dMe`, `me0m`, `EDC17CV41-EP-`, `EDC16.A000`) nettoyées.
  ADEM4 / ACM / MCM / MD1 / EDC17CVxx lus dans le nom du dossier.
- **Type** : `SCR_OFF`, `ST1`, `ORI` ; « Origine (stock) » est retiré si une
  vraie prestation (FAP / EGR / SCR / Stage) est aussi dans le nom.
  `9.3 CAT` (Caterpillar) n'est plus pris pour un Decat.
- Les dossiers `.cache` ne sont plus importés. Les fiches `.cache` déjà en
  base sont étiquetées `suspect`.

## v1.35.1
- **Importer une base `.db`** (Tableau de bord → Sauvegardes) : on dépose une
  sauvegarde (même d'une ancienne version, même d'un autre PC). La base
  actuelle est d'abord copiée dans `data/backups/`, le schéma est migré
  (`minhash_ver`, index…). Plus besoin de coller le fichier à la main.
- Les chemins des BIN (OneDrive, `D:\…`) ne sont pas réécrits : le matching
  (sha256 / MinHash / calibration) fonctionne sans les fichiers ; Auto-patch
  et Cartes 2D les attendent sur le disque.

## v1.35.0
- **Cartes 2D (Kennfeld)** : l'onglet Visualiseur devient **Cartes 2D**.
  Détection locale des tables 1D / 2D (axes 16 bits LE, Bosch-like : X collé à Y
  collé à Z). Grille colorée façon WinOLS, axes en en-tête, valeurs brutes.
- **Comparaison original / solution** : les cellules modifiées sont surlignées
  (ancienne valeur barrée + nouvelle). Liste à gauche, les cartes Δ en premier.
- **Réglage manuel** : offset, lignes × colonnes, bits, endian, signé, inversion
  X/Y — si la détection se trompe, tu cadres comme dans WinOLS.
- **Auto-patch → 2D** : si une zone de diff *est* une table (axes retrouvés
  juste avant), bouton **2D r×c** dans le rapport.
- Headers programmeur retirés avant le scan (offsets du dump complet).
- Pas de Damos : pas de facteur / unité. Valeurs brutes, volontairement.

## v1.34.0
- **Auto-patch 100 % serveur** : plus de téléchargement des deux BIN (jusqu'à 32 Mo × 2)
  dans le navigateur. Analyse (`/patch/analyze`) et génération (`/patch/apply`) tournent
  côté atelier. La prévisualisation n'écrit pas de dossier.
- **Headers programmeur** (KESS, Autotuner, PCMFlash, Alientech, CMD, MPPS…) : détectés
  et retirés (0x100–0x2000) pour comparer / patcher le *corps* ECU, puis recollés sur
  le fichier client. Un KESS +0x400 et un Autotuner du même ECU se patchent.
- **MinHash v2** : les blocs de padding (≥ 90 % de 00 ou FF) sont ignorés — deux EDC17
  différentes bourrées de 0xFF ne ressortent plus « binaires similaires ». Les fiches
  v1 restent comparables (le moteur calcule les deux versions). Bouton **Empreintes v2**
  (Solutions / Tableau de bord) pour recalculer les anciennes.
- **Archive locale `data/files/<id>/`** : original + solution copiés à l'import /
  enregistrement. Les liens ne cassent plus si OneDrive déplace le dossier source.
  Supprimer une fiche enlève aussi son archive (jamais le fichier d'origine).
- **Checksums Bosch additifs** (blocs 2 / 8 / 16 / 32 Ko, somme 16 bits LE directe ou
  complément) : corrigés automatiquement si le schéma est *clair*. Statuts
  `ok` / `corrige` / `inconnu` / `non_applicable`. **Jamais** « prêt à flasher » si
  inconnu (RSA / CSA non touchés — passe par WinOLS).
- Matching : sha256 du *corps* (sans header) reconnu comme fichier identique ;
  tailles compatibles à un header connu près.

## v1.33.0
- **Matching plus strict, portail plus honnête** :
  - plus de match par *sous-chaîne* d'identifiant (`"103"` dans `"1037551299"`) ;
  - similarité binaire uniquement si les tailles sont quasi identiques (±2 %), plus ±25 % ;
  - plateforme / libellé véhicule restent des indices **faibles** (score < 0,45) — ils ne
    déclenchent plus un « à vérifier » côté client ;
  - le portail décide avec des règles dédiées, pas avec `score ≥ 0,6` : *compatible*
    = sha256 identique **ou** calibration exacte + même taille ; *à vérifier* =
    calibration exacte (taille différente, ex. header) **ou** MinHash ≥ 85 % +
    même taille + même plateforme. Le reste = *non trouvé*.
- **Plusieurs prestations par original** : l'import crée une fiche par *type*
  détecté dans le dossier (Stage 1, FAP off, EGR off, E85…). Un doublon n'est
  plus « même sha256 » mais « même sha256 + même type ». Stage 1 + FAP off sur
  le même ORI cohabitent.
- **LAN multi-postes** : la dernière analyse (Enregistrer / Assistant) est
  liée à la *session* du navigateur, plus à une variable globale partagée.
- **`seed_demo.py` ne touche plus `data/solutions.db`** : écrit dans
  `data/demo.db` et refuse d'écraser une base qui contient déjà des fiches.
- **SQLite WAL + timeout 8 s** : import + portail en parallèle ne se marchent
  plus dessus (`database is locked`).
- **Sécurité** : plafond 64 Mo aussi sur l'outil interne, redirection `next`
  bornée, XSS échappée (résultats + portail), `X-Forwarded-For` ignoré sauf
  `CARTO_TRUST_PROXY=1`, cookie de session HttpOnly/SameSite.
- **Métier E85 / agricole / PL** : mots-clés E85 / flexfuel / éthanol, marques
  Claas, Fendt, Massey, Deutz, Kubota, Scania, MAN, John Deere, Komatsu…,
  plateformes SIM266 / SIM27x / Keihin. Les Damos (`.dam`) ne sont plus
  importés comme des dumps flash.

## v1.32.0
- **Badge « Demandes » en temps réel** : le compteur de demandes clients non
  traitées se rafraîchit automatiquement (toutes les 30 s) — un dépôt sur le
  portail apparaît sans avoir à recharger la page.
- **Portail prêt pour la mise en ligne** :
  - serveur de production **waitress** + lanceur dédié « Lancer le portail
    client (production).bat » (pare-feu inclus) ;
  - **limitation anti-spam** : 10 dépôts/heure par adresse (réglable via
    `max_depots_heure` dans portal_config.json, 0 = désactivé), compatible
    reverse proxy/tunnel (X-Forwarded-For) ;
  - guide complet « Mise en ligne du portail » dans le README (tunnel
    Cloudflare recommandé, ou reverse proxy), avec les précautions.
- Correctif : le numéro de version du portail était resté bloqué à 1.28.0
  dans sa bannière de démarrage.


## v1.31.0
- **Onglet « Demandes clients »** : les fichiers déposés sur le portail apparaissent
  maintenant directement dans l'outil interne — date, verdict (compatible / à
  vérifier / non trouvé), calculateur détecté, coordonnées laissées par le client.
  Pour chaque demande : **Analyser** (recherche immédiate des solutions en base,
  résultat affiché sous la demande), **Télécharger** le fichier déposé,
  **Marquer traité** / Rouvrir, **Supprimer**. Un badge sur l'onglet indique le
  nombre de demandes non traitées. La boucle portail → atelier est fermée :
  plus aucun dépôt ne peut passer inaperçu.

## v1.30.1
- **Correctif d'affichage** : la fenêtre Réglages ne défilait plus depuis l'ajout
  du Verrou d'accès et de la personnalisation du Portail client (contenu trop
  long, pas de scroll). Ajout d'une hauteur maximale avec défilement interne.

## v1.30.0
- **Correctif d'étiquette Mercedes/MCM** : sur un module MCM confirmé (ex. Claas
  Jaguar / OM471), le numéro à 10 chiffres autrefois étiqueté « Numéro Bosch (HW) »
  est maintenant reconnu comme « Numéro Mercedes (pièce) » — Detroit/MCM n'utilise
  jamais de calculateur Bosch, ce numéro est bien une référence Mercedes
  (00xxxxxxxx, la forme sans le préfixe A des références A0xxxxxxxx). N'affecte
  que les fichiers déjà identifiés comme Mercedes/Detroit ; aucun changement sur
  les autres familles (Bosch, Bosch/Siemens, Denso, Hitachi, Continental).

