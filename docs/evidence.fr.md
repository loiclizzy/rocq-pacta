# rocq-pacta: Indices sur la spec

[English](evidence.md) · [中文](evidence.zh.md) · **Français**

[README](../README.fr.md) · [Guide d'utilisation](guide.fr.md) · **Indices sur la spec** · [Agents](agents.fr.md) · [Référence](reference.fr.md) · [Choix de conception](design.fr.md) · [Fonctionnement interne et limites](internals.fr.md)

Comment rocq-pacta aide une personne à juger si un énoncé dit bien ce qui était voulu : exemples, sondes, tests de mutation et vérification par des cas.

---

## Indices sur la spec

Une preuve montre seulement que « l'implémentation satisfait l'énoncé ». Le noyau ne sait pas si l'énoncé est bien celui que l'on voulait : seule une lecture humaine peut le dire. Cette partie rassemble ce qui aide à bien lire. Rien de tout cela n'est une preuve, et rien n'entre dans la base de confiance : ajouter un exemple ne rend pas une validation périmée.

La fiche de relecture (`show`) et la page du théorème ont, sous l'énoncé, un bloc Indices (*Evidence*) qui répond aux trois premières questions ; la quatrième se pose à une personne et a sa propre page :

| Question | Source |
|---|---|
| Sur de petits exemples que je peux vérifier à l'œil, ces définitions se comportent-elles comme je le pense ? | Les déclarations `Example` du projet, rattachées aux définitions que mentionnent leurs énoncés |
| Ce théorème est-il applicable, dit-il vraiment quelque chose ? | Deux sondes automatiques, et les exemples dont la preuve utilise ce théorème |
| Si l'on modifie un peu une définition, quelque chose le remarque-t-il ? | Les tests de mutation, `rocq-pacta mutate` |
| Le résultat qu'attend une personne qui connaît le domaine est-il celui que donne la spec ? | La vérification par des cas, page web Vérifier par des cas (*Check by cases*) |

```text
Evidence - not proof: what suggests the statement means what you think
    premises    none
    statement   not provable by trivial automation
    examples    1 of 1 definition to read has one
    mutants     3 alternatives tried, 0 would go unnoticed
...
  -- Example.Spec.is_sorting_algorithm (definition)
    ...
      not   identity_is_not_sorting : ~ Spec.is_sorting_algorithm (fun l : list nat => l)
      not   dropping_is_not_sorting : ~ Spec.is_sorting_algorithm (fun _ : list nat => nil)
```

### Techniques de vérification utilisées

| Technique | Forme qu'elle prend ici | État |
|---|---|---|
| Exemples | Un `Example` est rattaché aux définitions dont il parle ; c'est aussi une question de la vérification par des cas | Présent |
| Témoins de non-vacuité | Les exemples dont la preuve utilise un théorème audité et qui n'ont eux-mêmes aucune prémisse | Présent |
| Sondes de vacuité / de trivialité | Déduire `False` des prémisses ; prouver directement par automatisation triviale | Présent |
| Tests de mutation | Modifier un endroit et voir si quelque chose le remarque ; c'est aussi la source des autres choix de la vérification par des cas | Présent |
| Exploration exhaustive sur un petit domaine / recherche par mutation | Autour d'un exemple, remplacer les nombres un par un (les arguments, et les nombres à l'intérieur des données utilisées par l'exemple) pour trouver les situations qui distinguent des specs voisines, et en faire de nouvelles questions | Présent (seulement les entiers naturels, un seul endroit à la fois) |
| Tests métamorphiques | Questions sur une règle : seuils et périodes | Présent (deux types de règles, déduites de 16 points) |
| Couverture de la spec | Parmi les définitions à lire, lesquelles sont testées par les questions, lesquelles sont seulement traversées, lesquelles ne sont jamais atteintes | Présent (au niveau des définitions, pas des branches) |
| Jugement d'un expert du domaine | Vérification par des cas : questions à choix multiples à l'aveugle et questions oui/non | Présent |
| Tests aléatoires fondés sur des propriétés | QuickChick | **Non intégré**. Essayé dans un switch séparé (QuickChick 2.2.0, Rocq 9.1.1) : la commande `QuickChick` fonctionne, de 0,2 à 0,4 seconde par propriété ; `QCDerive` dérive automatiquement des générateurs pour un `Inductive` ordinaire, mais échoue sur un `Record` (il produit un `Fixpoint`, et Rocq refuse un point fixe sur un enregistrement non récursif). Pour un projet dont les types de données sont surtout des `Record`, il est donc impossible d'en générer automatiquement les entrées ; c'est utilisable une fois les générateurs écrits à la main |
| Tests différentiels / de conformité | Extraire la spec et l'exécuter face au système réel ou aux vecteurs de test d'une norme | **Absent** : il faut de vraies traces ou de vrais vecteurs de test ; c'est la seule technique qui vérifie si « la spec correspond à la réalité » |
| Deux specs qui se confirment, théorèmes de cohérence sur la spec | Des preuves Rocq ordinaires | Écrits par une personne ou un agent ; l'outil ne les génère pas ; une fois écrits, ces théorèmes sont vérifiés comme les autres |
| Recherche de contre-exemples | Dans le genre de Nitpick | Absent : Rocq n'a pas d'équivalent mûr |
| Rétrotraduction par un modèle | Faire retraduire l'énoncé en langue naturelle par un modèle | Absent : il faut un modèle, et la traduction elle-même n'est pas fiable |

### Exemples

- **Un exemple s'écrit simplement comme un `Example` Rocq**, dans n'importe quel fichier, sans avoir à indiquer de quoi il parle : il est rattaché aux définitions que son énoncé mentionne. Un exemple qui commence par `~` ou se termine par `False` compte comme contre-exemple et est marqué `not`, ce qui signifie « ceci doit être rejeté ». Les exemples du projet d'exemple se trouvent dans `example/theories/Examples.v`.
- **Un agent peut écrire des exemples.** Ce qui compte, c'est l'énoncé : une personne le lit, le noyau le vérifie. La façon dont la preuve est écrite n'a pas d'importance.
- **Les exemples qui ne comptent pas sont listés avec la raison** : `Admitted`, preuve qui dépend d'un axiome que la politique n'autorise pas, ou vérification par le noyau désactivée en cours de route.
- **Les exemples dont la preuve utilise un théorème audité** sont listés à part, sous `applied in`. Ceux qui n'ont plus eux-mêmes de prémisse montrent que les prémisses du théorème peuvent effectivement être satisfaites ensemble. Si un théorème avec prémisses n'a aucun exemple de ce genre, la fiche de relecture le signale.
- **La validation enregistre les exemples que le relecteur voyait au moment de signer** (noms et hachages des énoncés). Si un exemple est ensuite supprimé ou modifié, la validation n'est pas périmée, mais la fiche de relecture l'indique avec `since the sign-off`.

### Sondes

Pour chaque théorème audité, deux sondes sont lancées automatiquement, chacune limitée à 3 secondes :

- Déduire `False` de ses prémisses par automatisation triviale. Si c'est possible, ce théorème ne pourra jamais servir.
- Le prouver directement par automatisation triviale. Si c'est possible, il dit peut-être moins que prévu.

L'automatisation triviale, ce sont `contradiction`, `discriminate`, `congruence`, `tauto`, `reflexivity`, `assumption`, plus `lia` si Stdlib est installée. Elle ne trouve que les problèmes évidents : ne rien trouver ne veut pas dire qu'il n'y a rien.

### Tests de mutation

```bash
rocq-pacta mutate
```

Chaque définition sur laquelle repose l'énoncé reçoit une petite modification (un mutant) ; le projet est reconstruit, et l'outil regarde si quelque chose ne compile plus :

| Résultat | Signification |
|---|---|
| `noticed` | Quelque chose ne compile plus ; l'outil indique quelle preuve, quel exemple ou quelle définition |
| `unnoticed` | Tout compile comme avant : aucune preuve ni aucun exemple du projet ne distingue le mutant de la définition d'origine |
| `invalid` | La définition modifiée ne passe pas elle-même la vérification de types ; elle ne compte pas |

Seul `unnoticed` est un fait solide. Les scripts de preuve sont fragiles : `noticed` peut signifier seulement qu'un script a cassé par hasard, et ne montre pas que la définition est juste ; `unnoticed`, en revanche, montre vraiment que cet endroit soit n'a aucune importance, soit n'a encore été vérifié par personne. Les mutants apparaissent dans la fiche de relecture, sous la définition concernée :

```text
      unnoticed alternative (<= to <, line 14):
        - Definition bounded (f : nat -> nat) : Prop := forall n : nat, f n <= n + 1.
        + Definition bounded (f : nat -> nat) : Prop := forall n : nat, f n < n + 1.
```

Ajoutez un exemple placé juste à la limite (ici, `Example successor_is_bounded : bounded S.`), relancez, et le mutant devient `noticed ... by example successor_is_bounded`.

Les types de modifications sont fixes et textuels, et chacune doit se comprendre d'un coup d'œil : `/\` et `\/`, `<=` et `<`, `=` et `<>`, `==` et `!=`, `&&` et `||`, `true` et `false`, `forall` et `exists`, `le` et `lt`, `min` et `max`, `+` et `-`, un nombre augmenté de un, un constructeur retiré d'un type inductif.

Coût et contrôle :

- Chaque mutant oblige à reconstruire le fichier modifié et tous les fichiers qui en dépendent. Cela se fait dans une construction séparée, sous `.trust/mutate/`, qui ne bloque pas les autres commandes ; les fichiers de cette construction sont copiés depuis les produits de compilation partagés, sans recompilation.
- Chaque exécution ne traite que les 40 mutants suivants (`--max N`, ou `--all`). L'ordre répartit le budget sur le plus de définitions possible : d'abord un mutant par définition, en commençant par les définitions mentionnées directement par l'énoncé. Sur le web, c'est une personne qui lance l'exécution en cliquant sur **Essayer 40 modifications** (*Try 40 changes*) ; elle tourne en arrière-plan et peut être arrêtée ; à l'arrêt, le mutant en cours de compilation est terminé et son résultat enregistré.
- Les résultats sont mis en cache selon le contenu. Si les sources n'ont pas changé, rien n'est relancé ; si un fichier change, seuls les mutants qu'il affecte sont relancés.
- `--only texte` ne teste que les définitions dont le nom contient ce texte ; `--jobs N` fixe le nombre de fichiers compilés simultanément (partagé entre les mutants) ; `--timeout secondes` limite le temps de compilation d'un fichier ; `--list` affiche seulement le plan, sans rien compiler.

### Vérifier par des cas (Check by cases)

Une personne qui connaît le domaine ne peut pas lire quatre cents définitions, mais elle peut répondre à « dans cette situation précise, quel devrait être le résultat ? ». **Vérifier par des cas** (*Check by cases*), dans la barre latérale, transforme les exemples du projet en questions de ce genre, à choix multiples. Toute la page se passe de lire la moindre ligne de Rocq, et aucune phrase n'y est écrite ou traduite par un modèle.

Une question est faite de quatre éléments, tous issus du projet lui-même et du noyau :

| Élément | Source |
|---|---|
| La situation (« Dans cette situation » (*In this situation*)) | L'expression à gauche du signe égal d'un `Example` : la fonction interrogée et chacun de ses arguments. Les arguments sont étiquetés avec les noms de paramètres de la fonction elle-même ; les données de test nommées que l'exemple utilise (par exemple une table de portes) sont calculées par le noyau, puis dessinées |
| La réponse de la spec | Le résultat de `vm_compute` sur cette expression par le noyau |
| Les autres choix | Les résultats que le noyau calcule pour la même expression après une modification d'un endroit dans une définition dont elle dépend (`<=` changé en `<`, branches échangées : les mêmes modifications que pour les tests de mutation) : **les réponses que donnerait une spec fausse mais très ressemblante**. Quand le type de la réponse a peu de valeurs (oui ou non, présent ou absent, l'autre cas d'une énumération), ces valeurs sont aussi proposées |
| Le graphique (« La même question pour les nombres voisins » (*The same question for the numbers around it*)) | Quand le dernier argument de la situation est un entier naturel, la même question est posée pour 16 nombres consécutifs, en partant de 4 en dessous, et les résultats sont alignés sur une ligne. Un trait vertical marque chaque endroit où le résultat change : c'est là que se trouve la limite de la spec |

Les questions ont cinq sources :

| Source | Ce que c'est | Technique de vérification utilisée |
|---|---|---|
| Les exemples eux-mêmes | Chaque `Example` du projet dont la valeur peut être calculée | Exemples + tests de mutation |
| **Situations trouvées par recherche autour des exemples** | Les entiers naturels des trois derniers arguments d'un exemple sont remplacés un par un par les 16 nombres qui les entourent, et le calcul est fait pour la définition d'origine et pour chaque définition modifiée. Quand un nombre fait donner un résultat différent à une modification qu'aucun exemple du projet ne distingue, cette situation devient une nouvelle question | Exploration exhaustive sur un petit domaine, avec les mutants comme cibles pour choisir les entrées |
| **Situations trouvées par recherche dans les données des exemples** | Les nombres contenus dans les données nommées qu'utilise un exemple (une table de portes, un lien) sont augmentés ou diminués de un, un par un, le reste ne changeant pas. Les modifications dont le résultat devient `None` ou une erreur (le plus souvent, des données devenues invalides) sont écartées. Là aussi, seules restent celles qui distinguent une modification qu'aucune autre question ne distingue | Recherche par mutation, avec les exemples comme graines |
| **Règles** | Quand un argument prend 16 valeurs croissantes et que le résultat ne change qu'une fois (un seuil) ou revient en cycle (une période), la question ne porte plus sur un point, mais sur la règle elle-même : « à partir de quel nombre le résultat change-t-il ? », « tous les combien de pas se répète-t-il ? ». Les autres choix sont les seuils ou périodes des définitions modifiées, et les nombres voisins | Tests métamorphiques : on demande comment le résultat doit changer quand l'entrée change |
| **Exemples propositionnels** | Des exemples comme `P a` ou `~ P a`, sans valeur à calculer mais déjà prouvés : la question est « est-ce vrai ? », oui ou non, et la réponse est la preuve vérifiée par le noyau | Exemples, avec la preuve comme réponse |

Les situations trouvées par recherche n'ont été écrites par personne, et la carte le dit : `A situation found by search`, avec l'exemple concerné, et quel argument (ou quel champ de quelles données) est passé de quelle valeur à quelle valeur. La recherche ne se fait qu'au voisinage des exemples (au plus deux questions par exemple, en choisissant d'abord celles qui distinguent le plus de modifications) ; la situation garde donc un sens ; si elle vous semble n'en avoir aucun, choisissez `I cannot tell`.

**La réponse à une question sur une règle porte sur un intervalle, pas sur un point.** Après votre réponse, la page affiche les résultats pour les 16 nombres et précise que le noyau les a calculés pour ces 16 nombres, mais que rien n'a vérifié si la règle vaut pour tous les nombres. Elle écrit aussi cette règle sous la forme d'un énoncé Rocq (par exemple `forall n : nat, n < 10 -> gate_open_at … n = false`), que vous pouvez confier à la personne ou à l'agent qui écrit les preuves : une fois prouvée, la règle passe de « essayée sur 16 nombres » à « vraie pour toutes les entrées ».

**La carte récapitulative montre la couverture** (« Ce que ces questions atteignent » (*What these questions reach*)) : les définitions à lire sont réparties en trois catégories. **testée** (*tested*) : une des réponses données ici distingue une de ses versions modifiées de l'original ; **traversée** (*run through*) : le calcul d'un exemple passe par elle, mais aucune réponse ne remarquerait qu'elle a été modifiée ; **intacte** (*untouched*) : aucun exemple ne l'atteint. Les deux dernières catégories se déplient pour montrer les noms : c'est là qu'il faut ajouter des exemples.

Mode d'emploi :

- **Choisir d'abord, voir ensuite.** Il y a au plus 5 choix ; leur ordre est fixé par le hachage de la question, si bien qu'on ne peut pas deviner lequel vient de la spec. Ce n'est qu'après votre choix que s'affichent la réponse de la spec, le commentaire de l'auteur de l'exemple et le graphique. Il existe aussi `None of these` et `I cannot tell`.
- **Accord avec la spec** : vert. La page indique de combien d'autres écritures cette réponse distingue la spec.
- **Désaccord avec la spec** : rouge, avec la ligne en cause : « si cette ligne de `insert` (`theories/Sort.v:13`) était écrite ainsi, la spec donnerait votre réponse », accompagné de la ligne avant et après. Une personne qui ne lit pas Rocq peut ainsi remettre à l'auteur non pas un « je trouve que ce n'est pas juste », mais une situation, le résultat qu'elle attend, le résultat réel de la spec, et la ligne suspecte de la définition. C'est à elles deux de juger si la spec est fausse ou si la personne se trompe ; la page ne tranche pas.
- **Les données sont dessinées sous leur forme naturelle.** Un enregistrement est une table de champs, une liste une table à une ligne par élément, une suite de oui/non une rangée de cases ; les éléments répétés sont regroupés en `× n`. Les grandes valeurs (tout un réseau) sont d'abord repliées en une ligne de résumé, et ne se déplient que sur clic.
- **Une question par carte, en commençant par les petites situations.** Les questions sont triées par taille de situation : celles qui s'expriment avec trois nombres passent avant celles qui demandent tout un réseau. L'ordre ne change pas avec les réponses ; une question répondue reste à sa place.
- **La phrase sous la barre de progression est la conclusion de la page** : `Answers that agree tell the spec apart from 13 of 55 small changes to its definitions that these cases can detect.` Chaque réponse concordante de plus écarte quelques « specs fausses mais très ressemblantes » de plus.

Choisir entre les réponses, c'est en fait choisir entre deux specs. C'est l'idée de toute la page : une personne n'a pas besoin de lire les définitions, seulement de juger entre leurs conséquences, et chaque conséquence est calculée par le noyau.

Les réponses sont enregistrées dans `.trust/answers.json` et dans le journal des événements (`case_answered`, `case_answer_withdrawn`), et vont dans git comme les validations : une fois que l'expert a répondu et soumis, l'auteur de la spec voit quelles situations ont été confirmées par quelqu'un et lesquelles font débat. Une réponse est liée à la question et à la réponse de la spec : si une définition change et que le résultat calculé change, la question devient une nouvelle question, et l'ancienne réponse ne compte plus. Comme les autres indices de cette section, les réponses n'entrent pas dans la base de confiance, ne font pas partie de la validation et n'empêchent pas de signer.

Les questions demandent des centaines d'appels au noyau ; elles ne sont donc calculées qu'une fois par état des sources, en arrière-plan ; la page affiche la progression, et les résultats sont mis en cache selon le contenu. Quand la modification et l'exemple sont dans le même fichier, une seule compilation suffit pour toutes les questions ; quand la modification est dans un autre fichier, les fichiers entre elle et l'exemple doivent être recompilés (toutes les preuves terminées par `Qed` sont sautées, seules les définitions comptent). Il y a un budget de temps (180 secondes) : le moins coûteux passe d'abord, et ce qui n'a pas pu être fait est indiqué honnêtement en bas de la page.
