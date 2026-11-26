# PacifIA

Assistant de bureau IA pour **Windows 11**, pilote par la voix (mot d'activation : "Fia"),
avec une architecture agents/tools (function calling Groq).

## Fonctionnalites

- Reconnaissance vocale hors ligne (Vosk) avec mot d'activation "Fia"
- Synthese vocale (pyttsx3 / espeak-ng)
- Connexion par reconnaissance faciale (webcam, MediaPipe)
- Controle d'applications (ouvrir/fermer/minimiser)
- Gestion de fichiers (recherche par nom sans extension, ouverture, lecture Word `.docx`, suppression avec confirmation)
- Creation de fichiers texte et copie du contenu d'un document dans un nouveau fichier Bloc-notes, sans ecraser un fichier existant
- Execution directe des commandes shell non destructives ; la suppression reste confirmee
- Controle de la musique via VLC (interface Remote Control, RC)
- Notifications systeme natives (dbus/notify2)
- Actions navigateur (ouvrir une URL, recherche web)
- Memoire locale persistante (SQLite) : historique, preferences, taches programmees
- Raisonnement et decision d'action via Groq (function calling), avec Gemini en secours si Groq atteint une limite

## Architecture

Le LLM principal (Groq) recoit a chaque requete la liste des outils disponibles
(`tools/registry.py`) et decide lesquels appeler. Si Groq atteint sa limite de tokens,
PacifIA bascule vers Gemini lorsque `GEMINI_API_KEY` est configuree. Le relais peut
poursuivre les etapes restantes apres un outil, sans repeter une action deja executee.
Ce relais depend toutefois de la disponibilite et de la compatibilite de l'API Gemini ;
il n'est pas garanti si le fournisseur de secours renvoie lui aussi une erreur.
Avec l'offre Gemini gratuite, Google indique que les contenus soumis peuvent servir
a ameliorer ses produits.

Les outils sont extensibles : ajouter une capacite revient a ajouter un outil dans
`tools/`, sans modifier le reste de l'orchestration.

```
main.py              Point d'entree : login facial, boucle vocale
core/brain.py         Orchestration Groq + function calling + memoire
core/memory.py        Base SQLite locale (historique, preferences, taches)
tools/registry.py     Registre central des outils exposes au LLM
tools/*.py            Implementation de chaque outil (apps, fichiers, musique, web, notifications)
voice/listener.py     Ecoute Vosk + detection du wake word
voice/speaker.py      Synthese vocale
auth/face_auth.py     Authentification par reconnaissance faciale legere
```

## Prerequis systeme (Windows 11)

- Une webcam et un micro
- Python 3.12 recommande
- [VLC](https://www.videolan.org/) installe.
  PacifIA active son interface Remote Control (RC) au lancement ; aucune
  configuration de l'interface web ni mot de passe VLC n'est necessaire.
- Une cle API Groq : https://console.groq.com
- Facultatif : une cle Gemini de secours : https://aistudio.google.com/apikey
- Le modele vocal Vosk francais : https://alphacephei.com/vosk/models
  (telecharger `vosk-model-fr-0.22` et le decompresser a la racine du projet)

## Installation

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Renseigner ensuite `GROQ_API_KEY` et les parametres requis dans `.env`.
`GEMINI_API_KEY` est facultative ; elle active le relais en cas de limite Groq.
Ne jamais partager ce fichier ni ses cles API.

## Utilisation

```powershell
python main.py
```

Au premier lancement, aucun visage n'est enregistre : le mot de passe administrateur
(defini dans `.env`) permet de creer le premier profil.

Pour parler, dites "Fia", attendez la reponse "Oui ?", puis prononcez votre demande,
par exemple :
- "Ouvre Firefox"
- "Cherche le fichier rapport dans mes documents"
- "Copie le contenu de notes.txt dans un nouveau fichier Bloc-notes"
- "Mets la musique en pause"

## Tests

Depuis l'environnement virtuel active :

```powershell
python -m unittest discover -s tests
python -m pip check
```

## Extensibilite

Pour ajouter un nouvel outil :
1. Implementer la fonction dans `tools/<module>.py`
2. L'enregistrer avec `register_tool(...)` dans le meme fichier
3. L'importer dans `tools/registry.py` -> `load_all_tools()`

Le LLM decouvre automatiquement le nouvel outil au prochain lancement.

## Limitations connues (v1)

- L'authentification faciale utilise une comparaison d'histogrammes (legere, adaptee
  a un CPU modeste), pas un embedding de type FaceNet : suffisant pour un usage
  mono-utilisateur, pas pour de la securite critique.
- Le relais Gemini est un secours au mieux : si les deux fournisseurs sont indisponibles,
  PacifIA ne peut pas produire de reponse conversationnelle. Les actions deja confirmees
  par les outils ne sont pas annulees.
- La lecture de fichiers texte prend en charge UTF-8 et l'encodage Windows-1252 ; les
  documents Word `.docx` sont lisibles, mais les PDF ne sont pas pris en charge.
- La copie vers Bloc-notes cree un nouveau fichier `.txt` dans Documents et l'ouvre ;
  elle ne colle pas dans une fenetre Bloc-notes deja ouverte.
- L'interface pywebview comprend la connexion, l'etat de PacifIA, les commandes
  tapees, l'historique et un mode widget reduit.
- Les taches programmees sont stockees en base, mais le scheduler (APScheduler) reste
  a brancher dans `main.py`.

## Licence

MIT

**Projet développé par Pacifique, AI Software Builder.**
