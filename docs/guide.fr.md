# rocq-pacta: Guide d'utilisation

[English](guide.md) · [中文](guide.zh.md) · **Français**

[README](../README.fr.md) · **Guide d'utilisation** · [Indices sur la spec](evidence.fr.md) · [Agents](agents.fr.md) · [Référence](reference.fr.md) · [Choix de conception](design.fr.md) · [Fonctionnement interne et limites](internals.fr.md)

Ouvrir un projet, que faire en cas de problème, la ligne de commande, le poste de relecture web, l'atelier de preuve et l'écriture avec des mots.

---

## Ouvrir un projet

Il faut Rocq 9.1 ou 9.2, dune et Python 3.9+. Toutes les commandes ci-dessous doivent s'exécuter dans un switch opam où Rocq est installé (préfixez-les par `opam exec --switch=<switch> --`) ; si vous l'oubliez, l'outil liste les switchs de cette machine où Rocq est installé et donne la ligne de commande complète, prête à copier.

```bash
rocq-pacta open
```

Tout commence ici. La commande démarre le service local et ouvre le navigateur ; si le répertoire courant n'est dans aucun projet, la page ne montre qu'un champ de saisie : **Ouvrir un projet ou un fichier** (*Open a project or a file*).

- Le champ complète les chemins comme un shell : il liste les dossiers et les fichiers `.v` du niveau courant ; les projets déjà configurés et les projets Rocq pas encore configurés portent chacun leur marque. ↑↓ pour choisir, ⇥ pour entrer dans un dossier, ⌥↑ pour remonter d'un niveau, ⏎ pour ouvrir.
- Vous pouvez aussi chercher à la souris : la première ligne de la liste, `..`, remonte d'un niveau ; chaque niveau de la barre de chemin, en haut, est cliquable ; à droite se trouvent Accueil (*Home*) et Démarré ici (*Started here*) (le dossier où l'outil a été lancé).
- **Parcourir…** (*Browse…*) ouvre la fenêtre de sélection de dossier du système (sous macOS, le sélecteur du Finder ; sous Linux, zenity ou kdialog). Si le dossier choisi est un projet, ou se trouve dans un projet, il s'ouvre directement ; sinon, son contenu est listé, avec la raison pour laquelle il ne peut pas être ouvert. Ce bouton n'existe pas pour un service joint par ssh ni sur une machine sans interface graphique.
- Vous pouvez ouvrir un dossier de projet, n'importe quel sous-dossier d'un projet, ou un fichier `.v` : ouvrir un fichier ouvre le projet auquel il appartient et mène directement à la preuve de ce fichier.
- En dessous figurent les projets ouverts récemment et un lien « Ouvrir le projet d'exemple ».
- Une fois le projet ouvert, cliquez sur le nom du projet en haut à gauche pour revenir à cette page et changer de projet.

Vous pouvez aussi donner directement le chemin : `rocq-pacta open example` ou `rocq-pacta open theories/Sort.v`. Si vous ne savez pas quoi taper, tapez seulement `rocq-pacta` : rien ne démarre ; l'outil dit seulement ce qu'est le répertoire courant et ce qu'il faut taper ensuite.

**S'il manque des bibliothèques, l'ouverture du projet le signale.** Le haut de la page du projet liste les bibliothèques que les sources chargent mais qui ne sont pas installées dans ce switch opam, ainsi que les paquets opam qui les fournissent (d'abord d'après les fichiers `*.opam` du projet, puis d'après l'étiquette `logpath:` des paquets du dépôt opam). Vous pouvez tout sélectionner ou seulement une partie. Dès que la carte apparaît, la page demande à opam son plan d'installation (`--dry-run`, une dizaine de secondes, rien n'est installé) ; si le plan ne contient que de nouveaux paquets, la carte affiche un bouton **Installer …** (*Install …*) qui installe en un clic ; dès que le plan rétrograderait, recompilerait ou désinstallerait un paquet déjà installé, la carte liste les paquets concernés et donne seulement la commande : c'est à une personne de décider. Pendant l'installation, la barre du haut et la carte indiquent seulement ce qui s'installe, dans quel switch, et la sortie d'opam ; une fois l'installation terminée, l'analyse est relancée automatiquement et la carte donne le résultat. Vous pouvez aussi installer vous-même dans un terminal, puis cliquer sur **Vérifier à nouveau** (*Check again*). Si un autre switch contient déjà ces bibliothèques, la carte propose un bouton « Rouvrir dans ce switch ». Si la version de Rocq exigée par le projet ne correspond pas à ce switch, c'est aussi indiqué ici : installer des bibliothèques ne résout pas ce cas. En ligne de commande : `rocq-pacta deps` (ajoutez `--plan` pour voir le plan d'installation sans rien installer).

**Un projet pas encore configuré s'ouvre aussi** (il a un `_CoqProject`, mais pas de `trust.json`). Une fois ouvert, vous pouvez voir ses fichiers et ses preuves, et écrire des preuves dans l'atelier de preuve ; simplement, aucun théorème n'est audité et rien n'est écrit dans le projet (la construction se fait sous `~/.cache/rocq-pacta/projects/`). La page du projet propose **Choisissez quoi auditer** (*Choose what to audit*) : cochez les théorèmes à garantir (vous pouvez les chercher par nom) ; la page affiche d'abord en entier le `trust.json` qui va être écrit, et n'écrit le fichier qu'après confirmation ; le projet devient alors audité, sur place. La même chose en ligne de commande : `rocq-pacta init`.

**Après la configuration, vous pouvez encore changer les théorèmes audités.** **+ Auditer d'autres théorèmes** (*+ Audit more theorems*), sous la liste des théorèmes dans la colonne de gauche (ou Auditer d'autres (*Audit more*), à droite de la section des théorèmes sur la page du projet), ouvre le même sélecteur, avec les théorèmes déjà audités précochés : vous pouvez chercher, en ajouter de nouveaux ou retirer les anciens. Avant d'écrire, l'outil explique ce qui va changer (quels théorèmes sont ajoutés, lesquels sont retirés, quels `spec_modules` s'ajoutent) ; vous pouvez déplier le nouveau fichier complet. En ligne de commande : `rocq-pacta audit add nom…` et `audit remove nom…` ; sans argument, la commande liste les théorèmes audités.

À la première ouverture d'un projet configuré, il faut le compiler entièrement ; la page indique le numéro du fichier en cours de compilation et le temps restant.

## En cas de problème

Chaque échec s'accompagne d'une carte **Ce que vous pouvez faire** (*What you can do*) qui liste ce que vous pouvez faire : chaque étape est un bouton, une destination ou une commande à copier, et la dernière est toujours **Reconstruire** (*Build again*).

| Échec | Étapes proposées |
|---|---|
| Erreur de compilation | Ouvrir le fichier et la ligne en erreur dans l'atelier de preuve ou dans l'éditeur ; si le projet semble avoir été compilé avec un autre switch opam, la première étape est de le rouvrir dans ce switch |
| Bibliothèque manquante | Voir la carte des bibliothèques manquantes ci-dessus |
| Rocq ou le plugin ne fonctionne pas dans ce switch | Passer à un switch qui fonctionne |
| `trust.json` inutilisable | Choisir à nouveau quoi auditer, ou corriger le fichier à la main |
| Fichier de projet illisible | Corriger le fichier de projet, ou ouvrir un autre projet |
| Erreur de l'outil lui-même | Copier l'erreur pour la signaler |

Sous la carte, vous pouvez déplier tous les switchs opam de cette machine où Rocq est installé : la version de Rocq de chacun, si rocq-pacta peut y fonctionner (le plugin prend en charge 9.1 et 9.2, et dune est nécessaire), quels modules chargés par le projet y manquent, et les indices montrant avec lequel le projet a été compilé. Il y a deux indices, et aucun ne demande d'exécuter quoi que ce soit : le `*.conf` laissé dans le projet par `rocq makefile` contient le chemin de Rocq utilisé (`COQMF_COQLIB`) ; la marque de version au début des `.vo` compilés à côté des sources est comparée au `Prelude.vo` de chaque switch. **Rouvrir dans …** (*Reopen in …*) fait que le service se remplace lui-même par `opam exec --switch=… -- rocq-pacta open`, avec le même port et le même jeton ; la page se reconnecte automatiquement ; sans reconnexion au bout d'une minute, elle donne la commande de démarrage. S'il y a des pas non enregistrés dans l'atelier de preuve, l'outil demande d'abord.

Les pages qui ont besoin des résultats de l'analyse (Vérifier par des cas (*Check by cases*), etc.) affichent la même carte quand la construction échoue. Quand un bouton échoue (Vérification finale (*Final check*), tests de mutation, installation), seul un bandeau refermable apparaît en haut de la page. Si le service est injoignable, la page donne la commande pour le redémarrer.

## Démarrage rapide (ligne de commande)

Vous pouvez faire la même chose sans ouvrir de navigateur :

```bash
opam exec --switch=<switch> -- rocq-pacta show -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta sign -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta verify -C example --report trust-report.json
```

À la première exécution, le plugin est compilé avec la chaîne d'outils courante ; le résultat va dans `_build/`.

La fiche de relecture affichée par `show` (extrait) :

```text
Example.Check.sort_correct
  proof       proved, no axioms
  sign-off    unsigned
  to review   9 lines

Statement
    Spec.is_sorting_algorithm Sort.sort

Subjects - what the theorem is about. Only the type is trusted; the body may change.
    Sort.sort : list nat -> list nat

Spec definitions - read these
  -- Example.Spec.is_sorting_algorithm (definition)
    Spec.is_sorting_algorithm =
    fun f : list nat -> list nat =>
    forall l : list nat,
    Sorted.Sorted le (f l) /\ Permutation.Permutation l (f l)
         : (list nat -> list nat) -> Prop

Assumptions - what the proof takes for granted
    none

Trusted libraries - hashed, not shown: 7 definitions
```

## Poste de relecture (web)

```bash
opam exec --switch=<switch> -- rocq-pacta serve -C example --open
```

Le service n'écoute que sur `127.0.0.1` et affiche au démarrage une adresse qui contient un jeton. La page et la ligne de commande utilisent le même code et affichent le même contenu. L'interface est en anglais, en chinois ou en français ; voir Langues.

Le jeton est placé après le `#` de l'adresse. La page le lit, le retire de la barre d'adresse et ne le garde que dans cet onglet. Donc, dans un nouvel onglet, ou après un redémarrage du service (chaque démarrage change de jeton), ouvrez de nouveau l'adresse complète affichée ; vous pouvez aussi la coller dans l'onglet déjà ouvert. Pour garder un jeton fixe, définissez la variable d'environnement `ROCQ_PACTA_TOKEN`.

| Page | Contenu |
|---|---|
| Accueil | La page affichée quand aucun projet n'est ouvert : un champ de saisie pour ouvrir un projet ou un fichier ; les projets récents |
| Projet | L'état actuel et l'étape suivante, voir ci-dessous |
| Théorèmes | La fiche de relecture, lue carte par carte : énoncé, indices, définitions, hypothèses, bibliothèques de confiance, validation ; si une validation est périmée, la différence au niveau du noyau vient en premier |
| Vérifier par des cas | Pour qui connaît le domaine mais ne lit pas Rocq : une série de questions à choix multiples dont les réponses sont calculées par le noyau. Voir « Vérifier par des cas » |
| Atelier de preuve | Les preuves du projet, listées par dossier ; cliquez sur l'une d'elles pour commencer à l'écrire ou à la réparer |
| Agents | Configuration de Claude Code en un clic, agents prêts à lancer et page de construction d'agents, autres outils de preuve, espaces de travail. Voir « Agents » |
| Propositions | L'explication de l'agent (marquée comme non vérifiée), la raison pour laquelle une approbation est nécessaire, l'effet sur la base de confiance de chaque théorème, le diff des fichiers |
| Registre | Toutes les hypothèses, les validations et leur historique, l'historique des propositions, à qui appartient chaque fichier, la politique, l'intégrité de la chaîne de hachage du journal ; dans un dépôt git, vous pouvez aussi passer une révision git au sas (comme `gate --base`) |
| Activité | Les sessions des agents et chaque événement |

Tout ce que fait la ligne de commande peut se faire sur la page, sauf démarrer le service lui-même (`serve`, `open`) et `mcp`, destiné aux agents (la page Agents le branche pour vous).

La barre du haut ne contient que le nom du projet (cliquez dessus pour changer de projet), la version de Rocq, l'indication que l'analyse est ou non à jour par rapport aux sources sur le disque, **Vérification finale** (*Final check*) et l'interrupteur **Environnement** (*Environment*).

### Interface

L'interface elle-même n'utilise que le noir, le blanc et le gris. La couleur sert uniquement à indiquer la source d'une affirmation ; quand une couleur apparaît, elle a donc un sens :

- Bleu : signé par une personne.
- Vert : vérifié par le noyau ; indique aussi « terminé » (un module entièrement signé, une Vérification finale (*Final check*) réussie).
- Pointillés ambre : affirmé par un agent, vérifié par personne.
- Rouge : une hypothèse, ou quelque chose qui a été bloqué.

Chaque page a au plus un bouton principal plein : l'action la plus importante de la page (signer, ouvrir, enregistrer, l'étape suivante sur la page du projet) ; les actions sur place ont un fond bleu clair ; les autres sont des boutons arrondis à fond gris clair. Seule la police d'interface du système est utilisée, le code est en police à chasse fixe, et la page n'envoie aucune requête vers l'extérieur. Le texte courant fait 15px, le minimum 12px ; les titres 32px, les titres de section 21px ; le contraste du texte secondaire dépasse 5:1 en mode clair comme en mode sombre. Les couleurs et les espacements sont des variables au début de `app.css`, un jeu pour le mode clair, un pour le mode sombre. Chaque entrée de la barre latérale ne montre que son nom ; son rôle est dans l'infobulle au survol, et il est rappelé en tête de chaque page ; quand la fenêtre est étroite, la barre latérale se réduit à une ligne de liens.

### Langues

La page s'affiche en anglais (par défaut), en 中文 ou en Français. Le sélecteur est dans la barre du haut et sur la page d'accueil ; chaque langue y est écrite dans sa propre langue, pour que quelqu'un qui n'en lit pas d'autre la trouve. Le navigateur retient le choix.

Ce qui n'est jamais traduit : le code Rocq et tout ce qui est dans un bloc de code, les noms de théorèmes, de modules, de fichiers et de dossiers, les commandes, et ce qu'une personne ou un agent a écrit (le message d'une proposition, un commentaire du source). La sortie du compilateur et d'opam est affichée telle quelle. La ligne de commande et tout ce qui est écrit pour les agents (`CLAUDE.md`, les outils MCP, les instructions d'un agent construit avec des blocs) restent en anglais.

Pour ajouter ou modifier un texte : l'écrire en anglais dans le code de la page, lancer `python3 tools/i18n_extract.py` pour voir les clés, ajouter le chinois et le français dans `tools/i18n/zh.json` et `tools/i18n/fr.json`, puis lancer `python3 tools/i18n_build.py`. `tests/test_i18n.py` échoue quand un texte n'a pas de traduction. Dans le navigateur, `I18N.missed()` dans la console liste ce qui a été affiché en anglais faute de traduction.

### Page du projet

La première page affichée après l'ouverture d'un projet, de haut en bas :

- **L'état en une phrase**, par exemple `1 of 2 audited theorems are signed. 1 is waiting for a person.`
- **L'étape suivante, en un bouton** : relire et signer le prochain théorème en attente, ou décider d'une proposition ; quand tout est signé, c'est **Lancer la vérification finale** (*Run the final check*) ; une fois la vérification réussie, c'est une marque verte. À côté, une ligne de liens pour qui ne lit pas Rocq : **Vérifier par des cas** (*Check by cases*).
- **La barre des dépendances** : toutes les déclarations dont dépendent les théorèmes audités, réparties en trois segments selon le graphe de dépendances du noyau lui-même, de largeur proportionnelle à leur nombre : **ce qu'une personne doit lire** (les définitions qui donnent son sens à l'énoncé, en bleu, la partie lue plus foncée), **ce dont seul le noyau a besoin** (les lemmes et définitions utilisés seulement dans les preuves, en vert, que personne n'a besoin de lire), **ce qui est accepté par confiance** (issu des bibliothèques de confiance, hachuré). Cette barre contient toute l'idée de l'outil.
- Les **propositions** qui attendent une décision.
- **Comment la spec est construite / Comment le projet est construit** (*How the spec is built / How the project is built*) : le schéma d'architecture, voir ci-dessous.
- **Les théorèmes audités** (*The audited theorems*) : une carte par théorème : nom, emplacement, premières lignes de l'énoncé, vérifié ou non par le noyau, état de la validation, quantité lue, et l'action à faire. **Auditer plus** (*Audit more*), à droite, change les théorèmes audités.
- **Comment fonctionne une relecture** (*How a review works*) : une explication en trois étapes (lire, juger, signer) et les touches ; repliable ; vous la retrouvez avec `?` ou depuis la barre latérale.
- **Où ça se trouve** (*Where it lives*) : la carte du projet. Chaque fichier source est un bloc dont l'aire est égale à son nombre de lignes, groupé par dossier, avec les mêmes couleurs que la barre des dépendances : il contient quelque chose qu'une personne doit lire, seul le noyau en a besoin, ou aucun théorème audité ne l'utilise (gris). Les modules de spec ont une bordure épaisse ; les fichiers qui contiennent des lemmes non prouvés ont un point rouge. Au survol, les chiffres du fichier s'affichent ; un clic mène à ses preuves dans l'atelier de preuve. Au-delà de 1500 fichiers, la carte s'arrête au niveau des dossiers.
- **Preuves** (*Proofs*) : le total et le nombre de preuves inachevées.
- **Petites modifications de la spec** (*Small changes to the spec*) : les tests de mutation ; cliquez sur **Essayer 40 modifications** (*Try 40 changes*) pour commencer.
- **Vérification finale** (*Final check*) : voir ci-dessous.

Un projet non configuré affiche la carte de choix des théorèmes à auditer, l'état des preuves et la carte des fichiers.

### Schéma d'architecture

L'interrupteur à droite du titre bascule entre deux schémas ; le choix est mémorisé dans le navigateur.

**La spec** (*The spec*) répond à la question « par où commencer la lecture ». Un énoncé peut reposer sur des centaines de définitions réparties dans des dizaines de modules ; si vous commencez n'importe où, chaque notion lue repose sur des choses pas encore lues. Ce schéma ne dessine que les modules dont les définitions donnent leur sens aux énoncés audités (en haut, il indique combien cela représente parmi tous les modules du projet), rangés en lignes :

- Un module est placé à la ligne qui suit celle du plus bas des modules qui l'utilisent. Ainsi, **chaque ligne n'utilise que les lignes situées en dessous**.
- **La ligne du haut contient ce sur quoi l'énoncé est directement écrit : commencez la lecture là.** La ligne du bas est la base de tout (identifiants, temps, etc.). En lisant vers le bas, chaque notion apparaît avant ce qui la compose.
- Chaque bloc est un module : son nom, le nombre de définitions à lire, le nombre de lignes ; la fine barre en bas représente sa longueur (la partie lue plus foncée). Un trait vertical à gauche signale un module nommé directement par un énoncé.
- La couleur du bloc indique où en est la relecture : bleu clair, encore à lire ; toutes les définitions marquées comme lues, bleu plus foncé, avec `✓ read · not signed yet` ; tous les théorèmes audités qui reposent dessus signés, vert plein, avec `✓ signed` ; une partie seulement signée, vert clair, avec `✓ signed · 1 of 2` ; une des signatures périmée parce que le contenu a changé, ambre. Au survol, le bloc indique avec quel théorème il a été signé et lequel il attend encore. L'état des signatures est mis à jour à chaque interrogation périodique.
- Les traits signifient « utilise » ; seuls ceux qui ne se déduisent pas d'autres traits sont dessinés (si A utilise B et B utilise C, le trait de A à C n'est pas dessiné). Au survol d'un module, seuls restent ceux qu'il utilise et ceux qui l'utilisent ; les autres s'estompent.
- Cliquez sur un module pour aller à sa première définition dans la fiche de relecture. **Commencer par le haut** (*Start at the top*) mène à la première définition de la ligne du haut.

**Projet entier** (*Whole project*) répond à la question « à quoi ressemble le projet » : chaque module du projet, rangé en lignes selon les relations d'import (`rocq dep` lit seulement les sources, sans compiler ; il ne relit que si les sources changent). La ligne du haut contient les modules que personne n'importe, et chaque ligne n'importe que les lignes situées en dessous. Les couleurs sont les mêmes que pour la barre des dépendances et la carte des fichiers : bleu, donne leur sens aux énoncés audités ; vert, utilisé seulement dans les preuves de ces théorèmes ; gris, utilisé par aucun théorème audité ; un trait vertical à gauche indique que le module contient des théorèmes audités, un point rouge qu'il contient des preuves inachevées. Cliquez sur un module pour aller à ses preuves dans l'atelier de preuve.

Dans les deux schémas, les modules qui ne tiennent pas sur une ligne sont repliés en `+ N more` ; au survol, les noms des modules repliés s'affichent ; au-delà de 400 modules, les traits ne sont plus calculés.

Pendant la relecture, les cartes de définition suivent l'ordre de La spec, et chaque carte indique à quelle ligne se trouve son module ; dans un module, l'ordre est celui de l'écriture dans le fichier source. En les parcourant une à une, vous suivez cet ordre de haut en bas.

### Vérification finale

C'est le même code que `rocq-pacta verify` en ligne de commande et que ce qui tourne en CI : le contrôle formel avant de livrer ou de fusionner. La section du même nom sur la page du projet liste les quatre étapes avant même l'exécution :

1. Recompiler chaque fichier source à partir de zéro, sans rien réutiliser de ce qui a déjà été compilé.
2. Revérifier le résultat de la compilation avec `rocqchk`, au lieu de se fier seulement au compilateur qui l'a produit.
3. Chaque théorème audité est entièrement prouvé (pas de `Admitted`) et ne dépend que des axiomes autorisés par `trust.json`.
4. Chaque théorème a été signé par une personne, et ce sur quoi il repose n'a pas changé depuis la signature.

Après l'exécution, chaque étape reçoit une coche ou une croix, et les problèmes sont listés sous l'étape en échec ; une étape non atteinte affiche `Not reached`, et `Skipped` si `rocqchk` n'est pas installé. Si l'échec est certain en l'état (des théorèmes encore non signés ou non prouvés), l'outil le dit avant l'exécution, avec des liens vers ces théorèmes, et le bouton de lancement n'est pas le bouton principal. Le résultat ne vaut que pour les sources, le `trust.json` et les signatures présents au moment de l'exécution ; si l'un d'eux change, l'en-tête n'affiche plus « passed » et la section indique que le résultat est périmé. La vérification est aussi lente que la première construction.

### Panneau Environnement

Pendant la relecture d'un énoncé ou l'écriture d'une preuve, une colonne **Environnement** (*Environment*), à droite de la page, indique dans quelles conditions ce projet a été vérifié :

| Groupe | Contenu |
|---|---|
| Chaîne d'outils (*Toolchain*) | Versions de Rocq et d'OCaml, switch opam, chemin de `rocq` |
| Bibliothèques (*Libraries*) | Les bibliothèques de confiance, le paquet opam et la version de chacune, et le nombre de définitions que les énoncés audités y utilisent |
| Projet (*Project*) | Fichier de projet, correspondances `-Q`/`-R`, arguments passés à rocq |
| Politique (*Policy*) | Nombre de théorèmes audités, nombre de modules de spec, axiomes et plugins autorisés |
| Fichiers compilés (*Compiled files*) | Taille des produits de compilation partagés, part réutilisée lors de la dernière construction, nombre de compilations simultanées |
| Outils (*Tools*) | Disponibilité du noyau, de `rocqchk`, du plugin d'analyse et de dune |
| Cette preuve (*This proof*) (atelier de preuve seulement) | Fichier et numéro de ligne, module, Section englobante, `Require` situés au-dessus, tactiques de clôture essayées automatiquement, requêtes disponibles, délai maximal par pas |

Le panneau est placé à côté du travail parce que tout cela fait partie du sens d'une validation et d'un `Qed` : le même énoncé, avec une autre version de Rocq, une autre version de bibliothèque ou un argument de plus, est un autre énoncé. Le bouton **Environnement** en haut à droite ouvre et ferme cette colonne ; son état est mémorisé. Le paquet opam associé à chaque bibliothèque est trouvé par nom de paquet, en lisant le répertoire des paquets du switch, sans lancer opam.

### Cartes de relecture

Les blocs de code ont quatre vues, à choisir dans le menu `View` en haut à droite : **Formule** (*Formula*) (rendu en formule mathématique : `f(x, y)`, `Σ`, `≤`, `∈` ; arguments implicites et coercions masqués ; les longues formules sont coupées et indentées sur ∀/∃, ⇒, ∧ ; les définitions s'écrivent `f(x, y) ≔ …`), **Lisible** (*Readable*) (par défaut : affiché comme le lit le fichier du théorème lui-même, avec les notations et les portées que ce fichier importe, soit `F <= R`, `A + 1` au lieu de `is_true (leq F R)`, `addn A 1`), **Développé** (*Expanded*) (notations, arguments implicites et coercions tous développés), **Terme du noyau** (*Kernel term*) (la forme normalisée qui est hachée ; ce sont exactement les caractères couverts par la validation). En vue Lisible, `<=` `>=` `<>` `->` `<->` `/\` `\/` `forall` `exists` `\in` sont en outre affichés par défaut comme ≤ ≥ ≠ → ↔ ∧ ∨ ∀ ∃ ∈ ; au survol d'un symbole, le texte d'origine s'affiche ; l'option **symboles mathématiques** (*math symbols*) du menu `View` les désactive.

**La relecture se fait carte par carte ; la page elle-même ne défile pas.** L'écran ne montre que trois choses : en haut, une ligne qui indique où vous en êtes dans l'ensemble ; au milieu, une carte ; en bas, une barre qui indique quoi faire ensuite. Si une carte est plus longue que la fenêtre, elle défile à l'intérieur.

L'ordre des cartes est fixe : c'est l'ordre de la relecture.

| Carte | Contenu |
|---|---|
| Énoncé (*Statement*) | L'énoncé découpé en trois parties (For every / if / then) et le texte imprimé par Rocq ; si la validation est périmée, une carte « ce qui a changé depuis la validation » vient avant ; après, une carte des termes qu'utilise l'énoncé |
| Indices (*Evidence*) | Exemples, sondes, modifications passées inaperçues |
| Définitions (*Definitions*) | D'abord une table des matières (les modules à lire, dans l'ordre de lecture, avec la part lue de chacun), puis **une carte par définition** |
| Hypothèses (*Assumptions*) | Ce que la preuve utilise sans le prouver |
| De confiance (*Trusted*) | Les définitions utilisées dans les bibliothèques de confiance ; cliquez sur un nom pour en voir une |
| Signer (*Sign*) | Trois confirmations et la signature |

La ligne du haut contient six onglets (ces six étapes, numérotées) et une fine barre : chaque segment de la barre est un module, de largeur proportionnelle à son nombre de définitions ; la partie colorée est ce qui a été lu ; le module courant est encadré. Un clic sur un onglet ou sur un segment y mène directement.

La barre du bas est toujours au même endroit : `← Previous` à gauche, l'action principale de la carte à droite. Sur une carte de définition, c'est `Mark read · next` ; sur les autres cartes, `Next`.

| Touche | Effet |
|---|---|
| `↵` | Avancer ; si la carte courante est une définition non lue, la marquer d'abord comme lue |
| `←` `→` (ou `k` `j`) | Carte précédente, carte suivante, sans marquer |
| `m` | Marquer ou démarquer la définition courante, sans bouger |
| `n` | Prochaine définition non lue |
| `/` | Champ de recherche : chercher une définition ou un constructeur par nom ; Entrée pour y aller |
| `?` | Explication et touches |

Se déplacer entre les cartes :

- **Les noms sont des liens.** Cliquez sur un nom dans l'énoncé ou dans une définition pour aller à la carte de cette définition ; cliquez sur un constructeur pour aller à son type inductif. Le bouton Retour du navigateur ramène à la carte que vous lisiez.
- **Les noms sont affichés en forme courte.** `Example.Spec.is_sorting_algorithm` s'affiche `is_sorting_algorithm` : c'est l'écriture la plus courte dont la fin n'est partagée par aucun autre nom de la page ; au survol, le nom complet du noyau s'affiche. L'option `short names` du menu `View` désactive ce raccourcissement ; la vue Terme du noyau n'est jamais modifiée.
- **Chaque définition indique où elle est écrite** (`theories/Spec.v:10`). Un clic déplie le source d'origine sous la vue du noyau, avec le commentaire qui le précède et les numéros de ligne ; `Open in editor ↗` ouvre cette ligne dans l'éditeur. Les exemples, les modifications passées inaperçues et le théorème lui-même portent le même lien d'emplacement ; `Proof`, à côté du théorème, mène directement à l'atelier de preuve, qui rejoue sa preuve.
- **Chaque carte a une adresse** (`?at=…`) : vous pouvez envoyer le lien à quelqu'un. Passer d'une carte à la suivante n'ajoute rien à l'historique du navigateur ; seul un saut en ajoute. Retour ramène donc « à la carte lue avant le saut », et non « à la carte précédente ».

**Vérifier par des cas (*Check by cases*) utilise les mêmes cartes** : une question par carte ; la fine barre du haut a un segment par question (vert : concordant, rouge : discordant, gris : sans réponse) ; après une réponse, `Next question` mène à la prochaine question sans réponse ; la dernière carte est le récapitulatif.

Quelques centaines de définitions ne se lisent pas d'une traite. Sous chaque carte de définition, l'action principale est `Mark read · next` :

- **Une carte lue porte `✓ read`** ; quand vous y repassez, l'action principale devient `Next`, avec `Mark unread` à côté.
- **La marque est liée au contenu lu** (la forme noyau de la définition), pas au nom. Si la définition change, la marque devient automatiquement caduque et la carte affiche `changed since you read it` ; si la définition revient à l'identique, la marque redevient valide. Ainsi, quand une validation est périmée, il suffit de relire les quelques définitions qui ont changé.
- **Une même définition ne se lit qu'une fois** : si plusieurs théorèmes reposent sur elle, elle compte comme lue dans la relecture de chacun.
- La progression apparaît à plusieurs endroits : le nombre sur l'onglet Définitions (*Definitions*) (`7/467`), la fine barre, la petite barre de chaque module sur la carte de table des matières, le schéma d'architecture, la barre latérale, la carte de signature. `Next unread` (`n`) mène à la prochaine définition non lue.

Les marques sont stockées dans `.trust/reading.json`, hors de git : c'est le relevé personnel du relecteur. Elles ne font pas partie de la validation et n'empêchent pas de signer.

Le code Rocq est coloré selon l'usage habituel : les commandes (`Theorem`, `Definition`, `Inductive`, `Qed`), les mots-clés de termes (`forall`, `fun`, `match`), les tactiques, `Prop`/`Type` et les nombres, les commentaires ont chacun leur couleur ; `Admitted`, `Axiom` et `admit` sont en rouge. C'est la même chose dans la fiche de relecture, pour l'énoncé, le script, les buts et les résultats de requête de l'atelier de preuve, et pour tous les diffs.

Par défaut, les liens d'éditeur ouvrent VS Code (`vscode://file/{path}:{line}`). Pour utiliser un autre éditeur :

```bash
rocq-pacta serve -C example --editor-url 'cursor://file/{path}:{line}'
```

Vous pouvez aussi définir la variable d'environnement `ROCQ_PACTA_EDITOR_URL` ; une chaîne vide masque les liens d'éditeur, et le source ne se lit alors que dans la page.

À la signature, la page envoie au serveur le hachage de la base de confiance qu'elle affiche ; le serveur reconstruit à partir des sources et n'enregistre la validation que si le résultat est identique. Si les sources ont changé après le chargement de la page, la validation est refusée et une nouvelle relecture est demandée.

Comme cette page permet de signer et d'approuver, elle prend les protections suivantes :

- Toutes les interfaces exigent le jeton. Le jeton est placé après le `#` de l'adresse : le navigateur ne l'envoie pas au serveur, et il n'apparaît pas dans les journaux.
- `Host` et `Origin` sont contrôlés, ce qui bloque le rebinding DNS et les requêtes intersites.
- Tout contenu du projet est affiché uniquement comme du texte : la page n'utilise pas `innerHTML` et applique une CSP qui interdit les scripts et styles en ligne. Même si l'explication d'une proposition écrite par un agent contient `<script>`, ce n'est qu'un bout de texte.

### Pour qui ne lit pas Rocq

Une personne qui connaît le domaine mais pas Rocq doit, elle aussi, pouvoir juger si un énoncé dit bien ce qu'elle veut. La fiche de relecture fait trois choses pour cela, et aucune d'elles **ne réécrit quoi que ce soit** : une réécriture serait un autre texte, alors que ce qui est signé, c'est le texte d'origine.

- **L'énoncé est découpé en trois parties** (première carte, « Ce qu'il dit » (*What it says*)) : **For every** donne les objets dont il parle, **if** ses prémisses, **then** la conclusion qu'il affirme. Le découpage est fait par Rocq, et chaque ligne est imprimée à partir du terme du noyau ; pour décider « prémisse ou objet », l'outil regarde s'il s'agit d'une proposition. Une conclusion qui est une conjonction est découpée en plusieurs lignes. Beaucoup de défauts de spec se trouvent dans les prémisses (des prémisses trop fortes, et le théorème ne s'applique presque jamais) ; isoler les prémisses est la vérification la moins coûteuse.
- **Les termes qu'utilise l'énoncé** (deuxième carte, « Les termes qu'il utilise » (*The words it uses*)) : les définitions nommées directement par l'énoncé sont listées une à une, chacune suivie du commentaire placé juste au-dessus d'elle dans le source, c'est-à-dire l'explication de l'auteur lui-même. Chaque carte de définition affiche aussi son commentaire en haut. Les commentaires ont le style « vérifié par personne » (pointillés ambre) : ils aident à comprendre, mais le noyau ne lit pas les commentaires, et rien ne détecterait un commentaire faux.
- **Le lexique des notations Rocq** (« Comment lire le Rocq de cette page » (*How to read the Rocq on this page*)) : une trentaine d'écritures, comme `forall`, `->`, `/\`, `match`, `fun`, `option`, expliquées chacune en une ligne, en commençant par celles qui apparaissent dans cet énoncé. Si vous cochez **expliquer Rocq** (*explain Rocq*) dans le menu `View`, chaque bloc de code est suivi de la liste des écritures qu'il utilise. Le lexique est le même pour tous les projets : il explique le langage, pas un morceau de code particulier.

Tout cela permet à un expert du domaine de comprendre le **niveau supérieur** : ce que dit l'énoncé, quelles sont ses prémisses, ce que signifie chacun des termes utilisés, puis de descendre en suivant le schéma d'architecture. Cela ne remplace pas la lecture de chaque définition : ce qui est signé reste le terme du noyau, et la personne qui signe reste responsable de son « j'ai lu ».

Comprendre est une voie ; l'autre est de **ne pas lire, mais répondre à des questions** : on donne une situation concrète, on demande quel devrait être le résultat, puis on regarde si la spec donne bien celui-là. C'est **Vérifier par des cas** (*Check by cases*) dans la barre latérale ; voir « Vérifier par des cas » ci-dessous.

## Atelier de preuve (preuves écrites à la main)

Cliquez sur **Atelier de preuve** (*Proof desk*) dans la barre latérale, ou sur **Prouver** (*Prove*) à côté de n'importe quel lemme Admitted.

**Les preuves sont listées dossier par dossier :**

- La ligne du haut donne le total et le nombre de preuves inachevées ; s'il y en a, elles sont d'abord listées à part (8 au plus, vous pouvez toutes les déplier).
- En dessous vient l'arborescence : les dossiers, puis les fichiers `.v`, puis les preuves de chaque fichier, dans l'ordre d'écriture. Chaque dossier et chaque fichier affiche le nombre de preuves, le nombre de preuves inachevées (en rouge) et une barre d'avancement : vous voyez quelle branche pose problème sans l'ouvrir.
- Un dossier qui ne contient qu'un sous-dossier est fusionné avec lui sur une seule ligne (`analysis/facts/`).
- Au départ, seul le premier niveau est déplié ; **Ouvrir tous les dossiers** (*Open all folders*) et **Tout fermer** (*Close all*) déplient ou replient tout d'un coup.
- Quand vous tapez dans le champ de filtre (ou cochez « non prouvées seulement » (*unproved only*)), seules les branches correspondantes s'affichent, dépliées automatiquement ; Entrée ouvre la première. Quand vous arrivez depuis la carte des fichiers de la page du projet, l'arborescence est directement dépliée jusqu'à ce fichier, mis en surbrillance.
- Seules les parties dépliées sont dessinées : même un projet de plusieurs milliers de preuves ne montre au départ que quelques lignes.

À l'ouverture d'une preuve, le script déjà présent dans le fichier est rejoué automatiquement jusqu'au premier pas en échec, et le curseur s'y arrête. L'atelier sert donc aussi bien à écrire une preuve depuis le début qu'à réparer une preuve cassée par une modification en amont.

**Trois lignes de contexte en haut** répondent à « où suis-je, à quoi sert ce lemme, pourquoi faut-il le prouver » :

| Ligne | Contenu | Source |
|---|---|---|
| Où (*Where*) | Fichier et numéro de ligne, module, Section / Module englobant, rang de la preuve dans le fichier, liens vers les preuves précédente et suivante | Source |
| Dit (*Says*) | Le commentaire `(** ... *)` au-dessus de l'énoncé | Source |
| Requis par (*Needed by*) | La chaîne de dépendances qui va d'un théorème audité jusqu'à ce lemme, par exemple `sort_correct ← sort_is_sorting ← insert_perm` | Le graphe de dépendances du noyau, termes de preuve compris |

Plus (*More*) déplie « qui l'utilise directement » et « qu'utilise-t-il ». Chaque nom de la chaîne est cliquable. Une longue chaîne n'affiche que ses deux extrémités ; la partie centrale se déplie sur clic.

**À gauche, le script avec un curseur ; à droite, le but.** Comme dans un IDE, le script est en deux parties : les pas au-dessus du curseur sont exécutés, ceux en dessous attendent. À droite s'affiche toujours l'état de la preuve au curseur.

**Avancer et reculer comme dans un IDE.** Au-dessus du volet du script, quatre boutons, avec à côté le numéro du pas atteint :

| Bouton | Touche | Effet | Équivalent dans un IDE |
|---|---|---|---|
| ↓ Pas (*Step*) | ⌥↓ | Exécute le pas suivant : si le champ de saisie contient quelque chose, c'est cela qui est exécuté ; seulement s'il est vide, le prochain pas en attente est exécuté | Forward |
| ↑ Retour (*Back*) | ⌥↑ | Recule d'un pas | Backward |
| ⇊ Tout exécuter (*Run all*) | ⌥⇧↓ | Exécute d'abord le contenu du champ de saisie, puis tous les pas en attente, et s'arrête au premier échec ; Esc arrête l'exécution en cours | Go to end |
| ⇈ Début (*Start*) | ⌥⇧↑ | Revient au début de la preuve | Go to start |
| Clic sur un pas | | Le curseur va directement à ce pas : un clic sur un pas exécuté recule jusque-là, un clic sur un pas en attente exécute jusque-là | Go to cursor |
| Modifier (*Edit*) | ⌥⏎ | Place le prochain pas en attente dans le champ de saisie pour le modifier avant de l'exécuter ; vider le champ supprime ce pas | Modifier directement le texte non exécuté |

**Le champ de saisie est au curseur, et ce que vous y écrivez est le pas suivant.** Après avoir tapé une tactique, Enter, ↓ Pas et ⌥↓ font la même chose : ils l'exécutent ; même s'il reste des pas en attente, elle passe avant eux. Quand vous cliquez sur un pas en attente, le contenu du champ est aussi exécuté d'abord, puis l'exécution continue jusqu'au pas cliqué.

Ces touches fonctionnent partout sur la page de preuve, sans que le focus soit dans le champ de saisie. Reculer ne demande aucun recalcul, car l'état après chaque pas est conservé ; seul l'avancement exécute vraiment. À l'ouverture d'une preuve déjà terminée, le script est entièrement exécuté, et le volet des buts affiche une ligne d'aide : appuyez sur ⇈ Début pour revenir au début, puis avancez pas à pas.

Touches dans le champ de saisie :

| Touche | Effet |
|---|---|
| Enter | Exécute la tactique saisie ; vous pouvez saisir plusieurs phrases à la fois ; le point final est ajouté automatiquement |
| ⇧Enter | Retour à la ligne |
| ⇥ | Si le champ est vide, adopte la première tactique capable de clore le but |
| ↑ / ↓ | Historique de saisie |
| ⌘S, ou saisir `Qed.` | Fait revérifier toute la preuve par le noyau avec `Qed`, puis l'écrit dans le fichier source |

- **Le même champ sert aussi aux requêtes** : `Search …`, `Check …`, `Print …`, `About …` n'entrent pas dans le script ; le résultat s'affiche en bas à droite, et un clic sur un nom du résultat l'insère dans le champ.
- **Essai automatique de clôture** : à chaque nouveau but, `assumption`, `reflexivity`, `easy`, `auto`, `eauto`, `lia`, `congruence`, `tauto`, `constructor` sont essayées en arrière-plan, l'une après l'autre ; seules celles qui ferment vraiment le but courant sont affichées. Les adopter ne demande pas de réexécution, car cet état est déjà calculé.
- **Les puces s'enchaînent automatiquement** : quand un sous-but est terminé, Rocq indique la puce suivante, et le champ de saisie est rempli pour vous.
- **Déplacer le curseur ne perd aucun pas et ne change pas l'ordre** : les pas reculés passent en tête de la file d'attente ; un pas repris dans le champ de saisie et modifié est remis dans la file, sous sa forme modifiée, avant que le curseur ne bouge. Quand un pas échoue, il est placé dans le champ de saisie avec l'erreur de Rocq, et les pas suivants continuent d'attendre.
- **Les changements sont signalés dans le but** : les hypothèses ajoutées ou modifiées par le dernier pas ont une bordure verte. Après un pas, seul ce que ce pas a lui-même dit s'affiche (avertissements, sortie de `idtac`), sans réimprimer le but.
- **Ce qu'il faut prouver reste toujours à l'écran** : l'énoncé est fixé en haut du volet du script, la conclusion du but courant en bas du volet des buts, et les hypothèses défilent au-dessus.
- **L'enregistrement ne touche que ce qui a changé** : les pas qui existaient déjà dans le fichier et qui tiennent toujours sont conservés tels quels, avec leur indentation et les commentaires entre les pas ; les nouveaux pas s'alignent sur la colonne des pas existants, et chaque puce revient à la colonne d'origine de son niveau. Si vous enregistrez sans rien avoir changé, le fichier ne change pas d'un octet (au plus, `Admitted.` est remplacé par `Qed.`). Avant d'enregistrer, l'outil vérifie que personne d'autre n'a modifié le fichier au-dessus de cette preuve.
- **Accolades** : quand `{ tac. }` est immédiatement suivi de `Qed.`, la dernière `}` compte comme un pas du script. Quand tous les buts sont faits mais qu'une `{` reste ouverte, la page le signale et remplit la `}` pour vous.
- **Des pas non enregistrés ? L'outil demande avant de les perdre** : avant de changer de projet, de rouvrir dans un autre switch ou de fermer l'onglet, la page compare le script du fichier à l'ouverture et le script actuel ; s'ils diffèrent, elle demande d'abord.

L'atelier de preuve travaille sur une copie fantôme des sources (`.trust/prove/`) et ne laisse aucun `.vo` dans le répertoire du projet. Comme le reste, ce n'est qu'une aide : après l'enregistrement, le projet est réanalysé normalement. L'atelier de preuve est un outil pour les personnes et ne passe pas par le sas.

## Écrire avec des mots

Relire est une moitié ; l'autre est d'écrire. **Write (Écrire)** dans la barre latérale transforme un énoncé dit en langage courant en Rocq, et l'atelier de preuve transforme une indication dite en langage courant en étapes de preuve. C'est Claude Code, l'assistant déjà présent sur cette machine, qui écrit ; rocq-pacta lui pose une question à la fois, sans outils, et ne manipule toujours aucune clé.

**Un énoncé.** Sur la page Write :

1. Dites ce qui doit être vrai, dans la langue de votre choix, et choisissez le fichier où il ira.
2. **Si vos mots peuvent se lire de plusieurs façons, on vous demande d'abord** : une courte question avec les lectures possibles (« faut-il compter les doublons, ou seulement les valeurs présentes ? »). Rien n'est écrit avant votre choix ; il repart avec vos mots.
3. Le brouillon est compilé par Rocq **là où il irait** (à la fin du fichier, dans le module par lequel le fichier se termine) avant de vous être montré. Si Rocq refuse, le rédacteur reçoit ce que Rocq a dit et réessaie, trois tours au plus.
4. Vous voyez le Rocq, la lecture qu'en fait le rédacteur dans votre langue, et si Rocq l'accepte. La carte a la bordure ambre en pointillés de tout ce que dit un agent : c'est le Rocq qui compte, la lecture est une affirmation.
5. **Add to the file** l'écrit. Un théorème entre comme `Admitted`, avec un lien pour le prouver dans l'atelier de preuve. Un brouillon que Rocq n'accepte pas ne peut pas être ajouté.

**Un résultat plus large.** Passez la page sur **A larger result** quand ce que vous voulez ne tient pas en un énoncé. Le rédacteur voit alors ce que le projet a déjà (chaque définition et chaque lemme du fichier et des fichiers qu'il charge, tels qu'ils sont énoncés, avec le commentaire placé au-dessus ; dans un grand projet il ne voit d'abord que les noms et demande ceux qu'il veut voir en entier), et répond par un plan en quatre parties :

| Partie | Ce que c'est | Qui vérifie |
|---|---|---|
| Le résultat | un `Theorem` | vous le lisez |
| Nouvelles définitions | seulement quand rien d'existant ne convient | vous les lisez : le résultat veut dire ce qu'elles disent |
| Reste à prouver | des lemmes, une phrase chacun, ajoutés comme `Admitted` | personne n'a besoin de les lire ; le noyau le fera quand ils seront prouvés |
| Déjà dans le projet | les définitions et lemmes existants sur lesquels il repose, avec fichier et ligne | déjà là |

Le résultat vient **avec sa preuve à partir des lemmes, réellement écrite**, et Rocq compile tout le plan avec les lemmes admis. Quand cela passe, le noyau a vérifié le plan : si les lemmes sont vrais, le résultat l'est. La décomposition ne relève donc du jugement de personne, et un lemme faux apparaît comme un lemme que nul ne peut prouver. Si aucune preuve du résultat à partir des lemmes ne passe en trois tours, la page le dit en ambre et le résultat serait lui aussi ajouté comme `Admitted`. **Add all of it to the file** l'écrit ; chaque lemme restant est un lien vers l'atelier de preuve, ou du travail pour l'agent « compléter les preuves Admitted ».

Sur le projet d'exemple, « après le tri, le premier élément est le plus petit de la liste d'origine » est revenu en 31 secondes sous la forme : un théorème, un nouveau lemme (`sorted_head_le`), trois choses réutilisées (`sort_is_sorting`, `sort`, `is_sorting_algorithm`), et une preuve du théorème en cinq étapes à partir d'eux, acceptée par Rocq au troisième tour.

**Une preuve.** Dans l'atelier de preuve, sous le script, une ligne *or say it* : « par récurrence sur l, puis simplifier ». Le rédacteur voit l'énoncé, les étapes déjà exécutées, le but, le fichier et ce que vous avez dit ; il répond par des tactiques, placées dans le script comme **étapes en attente**. Rien n'a été exécuté : Step et Run all les exécutent une à une comme des étapes que vous auriez tapées, et c'est le noyau qui dit lesquelles passent. Là où il n'est pas sûr, le rédacteur s'arrête et le dit.

Ce que cela ne change pas : un énoncé ajouté ainsi se lit et se signe comme un autre, une preuve est ce qui passe `Qed`, et le journal des événements note ce qui a été rédigé (`agent`) et ce qui a été ajouté (`human`). Un brouillon ne peut contenir ni `Axiom`, ni `Parameter`, ni `Require`, ni preuve.

Ce qui quitte la machine : le fichier où va l'énoncé (ou celui où se trouve la preuve), vos mots, le but et les messages d'erreur de Rocq sont transmis à Claude Code, qui les envoie à son modèle. Rien n'est envoyé avant que vous n'appuyiez sur le bouton.
