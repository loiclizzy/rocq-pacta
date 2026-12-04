# rocq-pacta

[English](README.md) · [中文](README.zh.md) · **Français**

> *Pacta sunt servanda* : les conventions doivent être respectées. Le théorème que vous avez signé doit rester exactement celui que vous avez signé.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/project-fr-dark.png">
  <img src="docs/images/project-fr-light.png" alt="La page de projet de rocq-pacta : un théorème audité qui attend d'être signé, ce dont il dépend (2 déclarations à lire, 6 dont seul le noyau a besoin, 7 admises sur parole) et comment la spec est construite" width="100%">
</picture>

Des agents LLM écrivent les preuves, le noyau les vérifie, et une personne confirme seulement « ce que dit le théorème est-il bien ce que je veux ? ». rocq-pacta donne à cette personne :

1. **La base de confiance** de chaque théorème : l'énoncé, toutes les définitions dont il dépend, et les axiomes utilisés par la preuve. C'est tout ce qu'une personne doit lire.
2. **La signature** de cette base de confiance. Elle porte sur le hachage du terme du noyau, pas sur le texte source.
3. **La vérification finale** (`verify`) : reconstruction propre à partir des sources déclarées, `rocqchk`, la politique, et la comparaison avec les signatures.
4. **Un sas d'écriture** pour les agents : une modification qui ne touche que des preuves passe directement ; une modification de la spec, de la politique ou des axiomes attend l'approbation d'une personne.
5. **Des agents** : Claude Code connecté à un espace de travail en un clic, avec des outils de preuve MCP ; chaque étape est consignée dans un journal des événements.
6. **Un poste de relecture web** local pour les fiches de relecture, les propositions et le registre, et les deux actions que seule une personne peut faire : signer et approuver.
7. **Un atelier de preuve** pour écrire ou réparer une preuve à la main, avec une réponse en quelques millisecondes à chaque pas.
8. **Des indices sur la spec** pour juger si un énoncé est juste : exemples, sondes, tests de mutation, et **Vérifier par des cas** pour les personnes qui ne lisent pas Rocq.
9. **Écrire avec des mots** : dites ce qui doit être vrai, ou comment une preuve doit aller, et Claude Code rédige le Rocq ; Rocq et vous décidez.

Les scripts de preuve et les implémentations peuvent changer librement sans toucher aux signatures ; si un seul caractère de la spec change (même s'il ne s'agit que du sens d'une notation), la vérification échoue.

## Installation

Il faut [opam](https://opam.ocaml.org/doc/Install.html) et Python 3.9 ou plus récent (déjà présent sur macOS et la plupart des Linux). L'outil s'installe dans un switch opam avec Rocq 9.1 ou 9.2, et son plugin Rocq est compilé pour ce switch pendant l'installation.

Si vous n'avez pas encore de switch avec Rocq :

```bash
opam switch create rocq-9.2 4.14.2
```

```bash
opam install --switch=rocq-9.2 dune rocq-core.9.2.0 rocq-stdlib
```

Installez l'outil dans le switch (opam pose deux questions ; répondez oui) :

```bash
opam pin add --switch=rocq-9.2 rocq-pacta https://github.com/loiclizzy/rocq-pacta.git
```

Ouvrez-le ; la page d'accueil propose le projet d'exemple :

```bash
opam exec --switch=rocq-9.2 -- rocq-pacta open
```

Avec le switch actif dans votre shell (`eval $(opam env --switch=rocq-9.2)`), `rocq-pacta` seul suffit. Pour mettre à jour :

```bash
opam update rocq-pacta && opam upgrade --switch=rocq-9.2 rocq-pacta
```

Pour désinstaller, `opam remove rocq-pacta`. L'outil garde aussi les projets ouverts récemment dans `~/.config/rocq-pacta/`, et dans `~/.cache/rocq-pacta/` la compilation des projets pas encore configurés, votre copie de l'exemple et les outils installés depuis la page ; supprimez aussi ces deux dossiers.

**Depuis un clone**, pour travailler sur l'outil lui-même :

```bash
git clone https://github.com/loiclizzy/rocq-pacta.git
```

```bash
cd rocq-pacta && opam exec --switch=rocq-9.2 -- bin/rocq-pacta open example
```

Le plugin est alors compilé au premier lancement (dans `_build/`, environ une minute), puis chaque fois que sa source change ; mettez à jour avec `git pull`.

## Démarrage rapide

`rocq-pacta open` lance un serveur local et ouvre le navigateur ; tout commence là. Tapez seulement `rocq-pacta` et il vous dit quoi taper ensuite.

Les mêmes étapes en ligne de commande, sur le projet d'exemple (`rocq-pacta` seul affiche où se trouve votre copie ; dans un clone, c'est le dossier `example/`). Afficher ce qu'une personne doit lire :

```bash
opam exec --switch=<switch> -- rocq-pacta show -C example
```

Signer :

```bash
opam exec --switch=<switch> -- rocq-pacta sign -C example
```

Lancer la vérification finale :

```bash
opam exec --switch=<switch> -- rocq-pacta verify -C example --report trust-report.json
```

Le [guide d'utilisation](docs/guide.fr.md) reprend tout cela pas à pas, avec des exemples de sortie.

## Ce qui est bloqué

| Situation | Résultat |
|---|---|
| Changer le script de preuve, ajouter des lemmes, modifier le corps de `sort` | Passe, le hachage ne change pas ; via le sas, prend effet directement |
| Affaiblir la spec (retirer un terme d'une conjonction) | La validation devient caduque ; via le sas, devient une proposition |
| Texte source inchangé, mais une `Notation` transforme `/\` en `\/` | La validation devient caduque ; `diff` montre la différence vue par le noyau |
| Introduire un axiome dans une preuve | La Vérification finale (*Final check*) échoue ; via le sas, devient une proposition, même si seuls les fichiers de l'agent ont changé |
| `Admitted`, ou un théorème écrit comme `Axiom` | Échec : non prouvé |
| Une fonction qui ne termine pas, écrite après `Unset Guard Checking` | Échec : la vérification par le noyau est désactivée |

Le tableau complet, avec un test pour chaque ligne, est dans la [référence](docs/reference.fr.md#ce-qui-est-bloqué).

## Documentation

| Page | Contenu |
|---|---|
| [Guide d'utilisation](docs/guide.fr.md) | Ouvrir un projet, problèmes, ligne de commande, poste de relecture web, atelier de preuve, écrire avec des mots |
| [Indices sur la spec](docs/evidence.fr.md) | Exemples, sondes, tests de mutation, vérifier par des cas |
| [Agents](docs/agents.fr.md) | Claude Code dans un espace de travail, agents assemblés, outils MCP, journal des événements |
| [Référence](docs/reference.fr.md) | Commandes, `trust.json`, base de confiance, structure de projet, ce qui est bloqué |
| [Choix de conception](docs/design.fr.md) | Pourquoi chaque partie fonctionne comme elle le fait |
| [Fonctionnement interne et limites](docs/internals.fr.md) | Grands projets, implémentation, limites connues, tests |

## Licence

MIT, voir [LICENSE](LICENSE).
