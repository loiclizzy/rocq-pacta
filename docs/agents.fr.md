# rocq-pacta: Agents

[English](agents.md) · [中文](agents.zh.md) · **Français**

[README](../README.fr.md) · [Guide d'utilisation](guide.fr.md) · [Indices sur la spec](evidence.fr.md) · **Agents** · [Référence](reference.fr.md) · [Choix de conception](design.fr.md) · [Fonctionnement interne et limites](internals.fr.md)

Connecter Claude Code à un espace de travail, les agents qu'une personne assemble, d'autres outils de preuve, les outils MCP et le journal des événements.

---

## Agents

Un agent est un assistant de programmation IA qui tourne sur cette machine. Il travaille dans un **espace de travail** : une copie privée des sources déclarées, sous `.trust/workspaces/<nom>/`. Ses modifications n'ont qu'un seul chemin pour revenir au projet : le **sas**.

### Sur la page

La page **Agents** de la barre latérale, de haut en bas :

- **La carte Claude Code.** Elle regarde d'abord si `claude` est présent sur cette machine (dans le PATH et aux quelques emplacements où l'installeur le place souvent). S'il est absent, elle donne la commande d'installation officielle. S'il est présent, elle n'a qu'un bouton principal, **Configurer Claude Code et l'ouvrir** (*Set up Claude Code and open it*) : il crée un espace de travail nommé claude, y écrit les fichiers que Claude Code lit au démarrage, puis, sous macOS, l'ouvre dans Terminal et y lance `claude` ; sur les autres systèmes, il donne une ligne de commande. Au premier démarrage, Claude Code demande s'il faut faire confiance à ce dossier et s'il faut utiliser les outils de rocq-pacta : répondez oui aux deux. En bas, la carte affiche l'état de la connexion d'après le journal des événements : connecté ou non, quel client, combien d'appels d'outils, quel est le dernier, et il y a combien de temps.
- **Agents que vous pouvez lancer** (*Agents you can run*). Trois sont fournis : compléter les Admitted, réparer les preuves qui ne compilent pas, raccourcir les preuves ; s'y ajoutent ceux que vous assemblez vous-même. Chacun se lance en un clic avec **Lancer dans Claude Code** (*Run in Claude Code*) : Terminal s'ouvre et Claude Code se met au travail avec ce subagent ; si rien n'est encore configuré, la configuration se fait d'abord automatiquement. Vous pouvez créer votre propre version d'un agent fourni avec **Personnaliser** (*Customize*).
- **+ Créer le vôtre** (*+ Build your own*) ouvre la page de construction. À gauche, des briques, en trois groupes : quoi faire (tous les Admitted, les Admitted d'un fichier, un lemme précis, les preuves qui ne compilent pas), les étapes (essayer d'abord l'automatisation, essayer hammer, chercher des lemmes, écrire pas à pas, vérifier le fichier, réessayer N fois avec une autre approche, soumettre au sas, rendre compte de ce qui reste), les règles (ne pas toucher à la spec, ne pas ajouter d'axiome, faire plus court, ne changer ni les noms ni les énoncés, une ligne d'explication par preuve). Faites glisser une brique vers la droite pour l'ajouter ; à droite, faites glisser pour réordonner ; un clic ajoute aussi une brique, × la retire ; les fichiers se choisissent parmi les fichiers sources du projet. En dessous s'affiche, en direct, le texte complet des instructions que recevra l'agent. L'agent est enregistré dans `.trust/agents/<id>.json` du projet, et écrit en même temps dans chaque espace de travail où Claude Code a été configuré. L'agent est exécuté par Claude Code ; rocq-pacta ne manipule aucune clé d'API.
- **Plus d'outils de preuve** (*More proof tools*) : d'autres outils Rocq open source, voir ci-dessous.
- **Comment la sécurité est assurée** (*How it stays safe*) : une explication en trois étapes, et les règles telles que les fixe le `trust.json` de ce projet : quelles modifications prennent effet directement (si `agent_paths` est vide, la page le dit franchement, « Rien n'entre directement » (*Nothing goes straight in*), et vous indique où ajouter des chemins), lesquelles attendent forcément votre approbation.
- **Espaces de travail** (*Workspaces*) : pour chaque espace de travail, les fichiers modifiés, et pour chacun s'il prend effet directement ou attend votre approbation ; **Aperçu** (*Preview*) (ce que ferait le sas, sans rien appliquer) ; **Soumettre pour l'agent** (*Submit for the agent*) (passer le sas à la place de l'agent ; le journal des événements enregistre alors `human`) ; et les instructions de connexion. Les autres applications compatibles MCP (Codex, Gemini CLI, Cursor) sont repliées tout en bas : créez un espace de travail et connectez-les à la main selon la configuration indiquée sur sa carte.

Fichiers écrits dans l'espace de travail par la configuration en un clic :

| Fichier | Contenu |
|---|---|
| `.mcp.json` | Le serveur MCP de rocq-pacta (outils de preuve et sas), et les outils supplémentaires activés |
| `CLAUDE.md` | Ce qu'est ce dossier, les règles du `trust.json` de ce projet, ce que fait chaque outil, comment soumettre |
| `.claude/settings.json` | Approuve ces outils MCP pour ce dossier seulement, pour éviter une question à chaque pas ; la modification de fichiers demande toujours confirmation |
| `.claude/agents/*.md` | Les agents à lancer, chacun comme un subagent Claude Code |

Le sas ne regarde que les sources déclarées, `trust.json` et `_CoqProject` ; quoi qu'un agent fasse à ces fichiers, ses modifications ne peuvent pas entrer dans le projet sans passer par lui.

### Autres outils de preuve

D'autres outils Rocq open source, que vous pouvez confier à l'agent en plus des outils propres à rocq-pacta. Chaque carte indique ce que fait l'outil, qui l'a fait, sa licence et la version de Rocq prise en charge. Les informations viennent de la page de chaque projet (2026-11-22).

| Outil | Installation | Remarques |
|---|---|---|
| rocq-live | En un clic : installé dans `~/.cache/rocq-pacta/agent-tools/venvs/rocq-live`, un environnement Python privé | Sessions de preuve en direct, 14 outils, sans coq-lsp ; il faut `coqtop` ou `rocq` dans le switch |
| rocq-mcp (LLM4Rocq) | En un clic : environnement Python privé, installé depuis git (absent de PyPI) ; Python 3.11 ou plus récent | 13 outils ; les outils interactifs exigent `pet` dans le switch (paquet opam `coq-lsp`, disponible pour 9.1, pas encore publié pour 9.2) |
| CoqHammer tactics | En un clic : passe par l'installation opam protégée utilisée pour les bibliothèques | `sauto`, etc. ; utilisé par la brique « Essayer hammer » (*Try hammer*) ; `hammer` lui-même exige en plus des prouveurs externes |
| rocq-mcp-evolve | Commande fournie | Exige `opam pin` ; ne compile pas avec OCaml 5.0 à 5.2 |
| RocqSolid | Commande fournie | Exige de remplacer le coq-lsp du switch par sa propre version patchée de coq-lsp ; Python 3.11 ou plus récent |
| Tactician | Commande fournie | Exige `opam pin` ; `tactician inject` change la manière dont le switch construit et propose de recompiler tous les paquets Rocq ; `tactician enable` modifie votre coqrc ; 9.1 seulement |
| rocq-skills | Commande fournie, installation dans Claude Code | Plugin Claude Code : des commandes comme `/rocq:prove` et quatre subagents |

Toute installation en un clic affiche d'abord les commandes qu'elle va lancer. Les outils Python sont installés chacun dans son environnement privé, sans toucher au Python du système ; en cas d'échec, l'installation est supprimée ; vous pouvez les retirer avec **Retirer** (*Remove*). Les outils opam ne sont installés que si cela ajoute seulement de nouveaux paquets ; si des paquets déjà installés devaient changer, la page liste les paquets concernés (par exemple, installer CoqHammer tactics dans un switch Rocq 9.1 ferait passer `rocq-stdlib` de 9.2.0 à 9.0.0) et donne seulement la commande. Chaque serveur MCP installé a un interrupteur **Donner à Claude Code** (*Give it to Claude Code*) ; activé, il écrit le serveur dans le `.mcp.json` de l'espace de travail, où il tourne dans le switch du projet. Les serveurs installés en plus ne travaillent que dans l'espace de travail, et leurs appels n'entrent pas dans le journal Activité (*Activity*) ; seul `trust_submit` de rocq-pacta peut faire entrer des modifications dans le projet.

Une section repliée liste les outils inutilisables, avec la raison : AutoRocq (Rocq 9.0, exige une clé d'API du genre OpenAI, pas de MCP), CoqPilot (extension VS Code, exige le coq-lsp de Coq 8.19), Rango (artefact de recherche : scripts d'évaluation et modèle entraîné), Cobblestone (paquet de reproduction seulement).

### En ligne de commande

```bash
opam exec --switch=<switch> -- rocq-pacta workspace new agent1 -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta submit -C example --workspace agent1 -m "ce qui a changé"
```

`submit` reconstruit d'abord l'espace de travail dans un répertoire vide, puis applique les règles suivantes :

| Modification | Résultat |
|---|---|
| Ne touche que des fichiers de `agent_paths`, la base de confiance des théorèmes signés ne change pas, les théorèmes qui étaient propres le restent | Écrite directement dans le projet |
| Touche un module de spec, `trust.json`, `_CoqProject`, ou un fichier hors de `agent_paths` | Une proposition est créée, le projet ne change pas |
| Ne touche que ses propres fichiers, mais introduit un axiome ou change la base de confiance d'un théorème signé | Une proposition est créée, le projet ne change pas |
| L'espace de travail ne compile pas | Rejetée, aucune proposition |
| Le même fichier du projet a aussi été modifié entre-temps | Rejetée ; il faut d'abord se remettre à jour |

Une proposition est un ensemble complet de changements : la modification de la spec et les preuves ajustées pour elle sont approuvées ensemble et appliquées ensemble. Du côté de la personne :

```bash
opam exec --switch=<switch> -- rocq-pacta proposals -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta proposal show <id> -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta proposal approve <id> -C example
```

`proposal show` donne le diff textuel des fichiers protégés et, pour chaque théorème, le changement de la base de confiance au niveau du noyau. L'explication jointe par l'agent est marquée « non vérifiée ». Approuver une proposition ne revient pas à signer les nouveaux énoncés : après l'approbation, l'ancienne validation est périmée, et la Vérification finale (*Final check*) échoue jusqu'à ce qu'une personne ait regardé avec `diff` et signé de nouveau avec `sign`.

### Outils MCP

En dehors de la configuration en un clic, toute application compatible MCP peut se connecter ainsi, avec le répertoire de travail de l'agent réglé sur le répertoire de l'espace de travail :

```json
{
  "mcpServers": {
    "rocq-pacta": {
      "command": "opam",
      "args": ["exec", "--switch=<switch>", "--", "/abs/path/bin/rocq-pacta",
               "mcp", "--workspace", "agent1", "-C", "/abs/path/project"]
    }
  }
}
```

| Outil | Rôle |
|---|---|
| `rocq_check` | Compile l'espace de travail de façon incrémentale et renvoie le fichier et la ligne de la première erreur |
| `rocq_open` | Ouvre un état de preuve au début de la preuve d'un lemme ou après une ligne donnée ; renvoie un identifiant d'état et les buts |
| `rocq_step` | Exécute une tactique sur un état. En cas de succès, renvoie un nouvel identifiant ; l'ancien reste valide, ce qui permet d'essayer plusieurs voies depuis le même état ; en cas d'échec, rien ne change |
| `rocq_goals` | Affiche les buts d'un état |
| `rocq_query` | Requêtes en lecture seule : `Search`, `Check`, `Print`, `About`, `Locate`, `Compute`, etc. |
| `trust_status` | Ce que ferait le sas de l'espace de travail maintenant : quelles modifications demandent l'approbation d'une personne, si tous les théorèmes sont prouvés |
| `trust_sheet` | La fiche de relecture que voit le relecteur |
| `trust_submit` | Passe le sas. Le seul outil qui peut modifier le projet |

Les outils de preuve n'écrivent aucun fichier : l'agent s'en sert pour explorer, puis écrit lui-même le script qui fonctionne dans les fichiers de l'espace de travail.

### Journal des événements

Chaque appel d'outil, soumission, proposition, approbation, validation, configuration en un clic et lancement d'agent est ajouté à `.trust/log/events.jsonl` ; chaque entrée contient le hachage de la précédente :

```bash
opam exec --switch=<switch> -- rocq-pacta log -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta log --verify -C example
```
