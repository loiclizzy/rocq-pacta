# rocq-pacta: Référence

[English](reference.md) · [中文](reference.zh.md) · **Français**

[README](../README.fr.md) · [Guide d'utilisation](guide.fr.md) · [Indices sur la spec](evidence.fr.md) · [Agents](agents.fr.md) · **Référence** · [Choix de conception](design.fr.md) · [Fonctionnement interne et limites](internals.fr.md)

Toutes les commandes, le fichier de politique `trust.json`, le contenu de la base de confiance, la structure de projet recommandée, et ce qui est bloqué.

---

## Commandes

| Commande | Rôle | Code de sortie |
|---|---|---|
| (sans commande) | Indique ce qu'est le répertoire courant et ce qu'il faut taper ensuite. Ne démarre rien | 0 |
| `open [chemin] [--port N] [--no-browser]` | Ouvre un projet ou un fichier `.v` dans le navigateur ; le chemin peut être n'importe quel sous-répertoire du projet. Sans chemin et hors d'un projet, la page demande quoi ouvrir | |
| `init [théorème…] [--find mot] [--coqproject fichier]` | Écrit le premier `trust.json` d'un projet Rocq. Sans nom de théorème, liste seulement les théorèmes du projet | 0 |
| `audit [add\|remove théorème…]` | Projet configuré : liste les théorèmes audités, en ajoute ou en retire. Les autres réglages ne changent pas | 0 |
| `status` | Une ligne par théorème : prouvé ou non, état de la validation, nombre de lignes à lire | 0 |
| `show [théorème]` | La fiche de relecture. `--explicit` développe notations, arguments implicites et coercions ; `--trusted` imprime aussi les définitions des bibliothèques de confiance | 0 |
| `diff [théorème]` | Ce qui a changé dans la base de confiance depuis la validation | 1 s'il y a un changement |
| `sign théorème` | Enregistre une validation humaine dans `.trust/signoffs.json` | 0 |
| `verify` | La Vérification finale (*Final check*), pour la CI. `--allow-unsigned`, `--strict`, `--skip-rocqchk`, `--report FILE` | 1 en cas d'échec |
| `workspace new\|list\|status [nom]` | Crée un espace de travail, les liste, montre ses modifications et à qui elles reviennent | 0 |
| `submit --workspace nom -m explication` | Le sas d'écriture | 1 si rejeté |
| `proposals` | Liste les propositions en attente d'approbation ; `--all` inclut celles déjà traitées | 0 |
| `proposal show\|approve\|reject <id>` | Afficher, approuver, rejeter | 0 |
| `gate [--base REF]` | Contrôle git sans espace de travail : par rapport à une ref, des fichiers que seule une personne peut modifier ont-ils été touchés ? | 1 s'ils l'ont été |
| `deps [--plan]` | Les bibliothèques que les sources chargent mais qui ne sont pas installées, et les paquets opam qui les fournissent ; `--plan` demande à opam ce que ferait l'installation, sans installer | 1 s'il manque des bibliothèques ou si la version de Rocq ne convient pas |
| `mutate` | Tests de mutation. `--only texte`, `--max N`, `--all`, `--jobs N`, `--timeout secondes`, `--list` | 0 |
| `log` | Le journal des événements ; `--verify` contrôle la chaîne de hachage | 1 si la chaîne est rompue |
| `mcp --workspace nom` | Démarre le serveur MCP (stdio) | |
| `serve [--port N] [--open] [--editor-url URL]` | Démarre le poste de relecture web, en écoute locale seulement. `--editor-url` est le modèle des liens « ouvrir dans l'éditeur » | |

`status`, `show` et `diff` réutilisent le cache si les sources n'ont pas changé ; `sign` et `submit` reconstruisent à chaque fois de façon incrémentale à partir des sources actuelles ; `verify` reconstruit entièrement à chaque fois.
`sign`, `proposal approve` et `proposal reject` demandent de taper `yes` dans le terminal (ou de passer `--yes`).
Toutes les commandes qui compilent acceptent `--jobs N`, le nombre de fichiers compilés simultanément.

## Le fichier de politique `trust.json`

```json
{
  "coqproject": "_CoqProject",
  "theorems": ["Example.Check.sort_correct"],
  "spec_modules": ["Example.Spec", "Example.Check"],
  "subjects": ["Example.Sort.sort"],
  "trusted_libraries": ["Corelib", "Stdlib"],
  "allowed_axioms": [],
  "agent_paths": ["theories/Sort.v", "theories/SortProofs.v", "theories/Examples.v"]
}
```

- `theorems` : les théorèmes à auditer, en nom pleinement qualifié.
- `coqproject` : le fichier de projet, qui peut se trouver dans un sous-répertoire ; ses chemins sont relatifs à son propre répertoire, peuvent contenir `..`, mais ne peuvent pas pointer hors du projet.
- `spec_modules` : les modules qui appartiennent aux personnes. Leurs définitions apparaissent dans la fiche de relecture et doivent être lues.
- `subjects` : les objets que les théorèmes vérifient, en nom pleinement qualifié. Seul leur type entre dans la base de confiance ; leur corps peut changer librement. Vide par défaut : ce qui n'est pas déclaré est lu en entier.
- `trusted_libraries` : les bibliothèques externes auxquelles on fait directement confiance. Leurs définitions entrent dans le hachage, mais ne sont pas listées une à une.
- `allowed_axioms` : les axiomes dont les preuves peuvent dépendre, en nom pleinement qualifié.
- `agent_paths` : les fichiers que les agents peuvent modifier directement, en motifs glob ; `*` peut traverser les répertoires. Tout ce qui n'est pas listé demande l'approbation d'une personne ; les fichiers des modules de spec restent protégés même s'ils correspondent à un motif.
- Il existe aussi `allowed_rocq_args` (les `-arg` autorisés dans `_CoqProject`) et `allowed_plugins` (les plugins autorisés pour `Declare ML Module`).

Quels fichiers reviennent aux agents se décide toujours d'après le `trust.json` du projet, jamais d'après la copie qui se trouve dans l'espace de travail.

## Ce que contient la base de confiance

L'énoncé du théorème (pas sa preuve) est parcouru transitivement, et chaque nœud est rangé dans une catégorie :

| Rôle | Signification | Dans la fiche de relecture |
|---|---|---|
| `spec` | Définie dans un module de spec | Imprimée en entier ; doit être lue |
| `subject` | Objet vérifié déclaré dans la politique, par exemple `sort` | Seul le type est imprimé ; le corps n'est pas dans la base de confiance |
| `axiom` | Axiome dont dépend la preuve | Son énoncé est imprimé |
| `outside_spec` | Influe sur le sens de l'énoncé, mais est définie hors des modules de spec | Imprimée en entier, avec un avertissement |
| `trusted` | Vient d'une bibliothèque de confiance | Seul le nom est listé |

`subject` ne s'applique qu'aux définitions de niveau terme déclarées dans `subjects` de `trust.json` et mentionnées directement par l'énoncé lui-même. Les types, prédicats et types inductifs ne peuvent pas être des `subject` ; ce qui est référencé dans le corps d'une autre définition non plus : dans ces deux cas, un avertissement est émis et la définition est lue en entier. Pour une fonction mentionnée directement par l'énoncé mais non déclarée, la fiche de relecture signale qu'elle peut être déclarée.

## Structure de projet recommandée

```text
theories/Spec.v        écrit par une personne : la spec
theories/Check.v       écrit par une personne : le théorème final, qui reprend la preuve de l'agent avec exact
theories/Sort.v        écrit par l'agent : l'implémentation
theories/SortProofs.v  écrit par l'agent : les preuves
theories/Examples.v    écrit par l'agent, lu par une personne : les exemples (indices sur la spec)
trust.json             à la personne
.trust/signoffs.json   à la personne
.trust/answers.json    réponses à Vérifier par des cas
.trust/proposals/      écrit par le sas, décidé par une personne
.trust/log/            ajout seulement
.trust/agents/         agents construits par une personne et outils activés
```

`Check.v` contient `Theorem t : Spec.P Impl.f. Proof. exact Proofs.t. Qed.` : la vérification de conversion de types du noyau garantit que ce que l'agent a prouvé est bien la phrase écrite par la personne.

## Ce qui est bloqué

Chaque ligne ci-dessous a un test correspondant dans `tests/`.

| Situation | Résultat |
|---|---|
| Changer le script de preuve, ajouter des lemmes, modifier le corps de `sort` | Passe, le hachage ne change pas ; via le sas, prend effet directement |
| Affaiblir la spec (retirer un terme d'une conjonction) | La validation devient caduque ; via le sas, devient une proposition |
| Texte source inchangé, mais une `Notation` transforme `/\` en `\/` | La validation devient caduque ; `diff` montre la différence vue par le noyau |
| Introduire un axiome dans une preuve | La Vérification finale (*Final check*) échoue ; via le sas, devient une proposition, même si seuls les fichiers de l'agent ont changé |
| `Admitted`, ou un théorème écrit comme `Axiom` | Échec : non prouvé |
| Une fonction qui ne termine pas, écrite après `Unset Guard Checking` | Échec : la vérification par le noyau est désactivée |
| `Declare ML Module` dans le source | Rejeté avant même la compilation |
| `-arg -type-in-type` ajouté dans `_CoqProject` | Rejeté |
| Des `.vo` anciens ou falsifiés laissés dans le répertoire | Sans effet : seules les sources déclarées servent à la reconstruction |
| Des définitions encapsulées derrière une signature de module, comme les réels de la bibliothèque standard | Pas signalées à tort comme axiomes ; le résultat concorde avec `Print Assumptions` |
| Modifier `trust.json` dans l'espace de travail pour s'accorder des droits | Devient une proposition |
| Falsifier les fichiers d'enregistrement de l'espace de travail | Le sas n'en dépend pas : rien ne passe |
| Écrire dans `CLAUDE.md`, `.mcp.json` ou `.claude/` de l'espace de travail | Le sas ne regarde pas ces fichiers : rien n'entre dans le projet |
| Envoyer `BackTo`, `Quit`, `Redirect` ou `Declare ML Module` dans les outils de preuve | Rejeté |
| Modifier une entrée au milieu du journal des événements | `log --verify` signale l'emplacement |
| Interface web sans jeton, avec un mauvais `Host`, ou depuis un autre site | Rejeté |
| Les sources changent après l'ouverture de la page de relecture, puis vous cliquez sur signer | Rejeté ; il faut recharger la relecture |
| Enregistrer une preuve qui a encore des buts ouverts, ou qui utilise `admit` | Rejeté |
| Après l'ouverture d'une preuve, le fichier est modifié au-dessus d'elle, puis vous enregistrez | Rejeté ; il faut rouvrir |
| Un fichier source est supprimé, mais son ancien `.vo` reste dans le répertoire de construction incrémentale | L'ancien produit est effacé et ne peut pas satisfaire un `Require` |
