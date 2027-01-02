# about-us-ai-service

## Configuration

Le chat utilise le modèle Gemini configuré par `APP_CHAT_MODEL` (par défaut
`gemini-2.5-flash`) et la même clé `APP_GEMINI_API_KEY` que l'indexation.

Copier `.env_example` vers `.env` puis renseigner PostgreSQL (`APP_DB_HOST`,
`APP_DB_PORT`, `APP_DB_NAME`, `APP_DB_USER`, `APP_DB_PASSWORD`, ou une URL complète
dans `APP_DATABASE_URL`), le jeton interne et l'URL Supabase. `.env` est ignoré par
Git : ne jamais le commiter. `APP_INTERNAL_API_TOKEN` fait au moins 16 caractères.

- `APP_INTERNAL_API_TOKEN` : jeton Bearer partagé avec le backend NestJS.
- `APP_SUPABASE_URL` : URL du projet Supabase (`https://xxx.supabase.co`). **Seul cet
  hôte** est autorisé pour télécharger les documents (API et worker). Sans elle,
  toute demande est refusée.

Appliquer les migrations avant de démarrer l'API et le worker :

```powershell
alembic upgrade head
```

`GET /health` renvoie `{"status": "ok"}` pour le contrôle de disponibilité HTTP.

## Chat et périmètre RAG

`POST /chat` reçoit l'historique de conversation (rôles `user` et `model`) et renvoie
la réponse du modèle Gemini configuré par `APP_CHAT_MODEL`. L'appel doit inclure le
jeton interne Bearer. Le chat est stateless : l'appelant transmet l'historique à chaque
requête.

**Le périmètre est obligatoire** : `allowedEspaceIds` est une liste non vide d'UUID
d'espaces autorisés, calculée par NestJS à partir des memberships de l'utilisateur.
Sans `allowedEspaceIds` ni `noContext: true`, l'API répond `422` (fail closed). Même un
appel direct avec le jeton interne ne peut pas lire de documents hors de ce périmètre :
la requête SQL applique toujours `document.espace_id IN (allowedEspaceIds)`, en
intersection avec `espaceId` et `resourceIds` si fournis. Si `espaceId` ou l'un des
`resourceIds` est hors périmètre, aucune référence n'est récupérée et le modèle répond
sans contexte RAG (`200` avec le message de repli, sans `references`). Si la recherche
ne trouve aucun extrait, le modèle n'est pas appelé et le même message de repli est
renvoyé.

Pour répondre sans aucun contexte RAG (utilisateur sans espace, ou filtre refusé par
NestJS), envoyer `noContext: true` : la récupération est ignorée et le message de repli
est renvoyé; le modèle ne répond jamais librement sans contexte.

**Pas de preuve, pas de réponse inventée.** Avec `noContext: true` (utilisateur sans
espace, ou filtre refusé par NestJS), ou quand aucun passage n'est trouvé dans le
périmètre, le modèle n'est pas appelé : la réponse est exactement « Le contexte ne
permet pas de répondre à cette question. », sans `references`.

```json
{
  "messages": [
    {"role": "user", "content": "Bonjour, peux-tu te présenter ?"}
  ],
  "allowedEspaceIds": ["b64a6339-82a9-4caa-a43f-7e369c209c82"],
  "espaceId": "b64a6339-82a9-4caa-a43f-7e369c209c82",
  "resourceIds": ["3136fc2f-cbc4-40df-a13c-d9aab176f22b"]
}
```

`espaceId` (optionnel) et `resourceIds` (optionnel) affinent la recherche dans le
périmètre. `generateTitle: true` ajoute un titre de conversation proposé par le modèle.
Réponse : `{"message": {"role": "model", "content": "..."}, "references": [...], "title": "...", "model": "..."}`,
où chaque référence contient `resourceId`, `espaceId`, `version`, `page`, `text`, `boxes`
et `nom` (nom du fichier importé, si renseigné). `model` indique le modèle ayant généré
la réponse. Si le modèle répond que le contexte ne permet pas de répondre, `references`
est omis : aucun passage n'est exposé.

## Recherche hybride et recherche directe

Le chat et la recherche directe utilisent la même recherche hybride, toujours
limitée aux espaces autorisés : les 20 meilleurs passages par similarité vectorielle
(`chunk.embedding`) et les 20 meilleurs en plein texte français
(`to_tsvector('french', text) @@ websearch_to_tsquery(...)`, classés par `ts_rank_cd`)
sont fusionnés par Reciprocal Rank Fusion (k = 60). Un passage trouvé par les deux
recherches remonte devant les autres. Migration `0008_chunk_fulltext_index` (index GIN).

Seuil de pertinence : la partie vectorielle ne garde que les passages dont la distance
cosinus à la question est au plus `APP_SEARCH_MAX_DISTANCE` (0,38 par défaut, `off`
pour le retirer). Sans lui, une question hors sujet (« pokemon ») renvoyait quand même
les passages les moins éloignés. La partie plein texte n'a pas de seuil : un mot
présent tel quel dans un document est toujours trouvé. Quand le chat porte sur des
documents choisis (`resourceIds`), le seuil ne s'applique pas. Pour régler la valeur
sur la base réelle (lecture seule) ; 0,38 vient d'une mesure du 2 janvier 2027 sur la base
de prod (3 documents) : questions pertinentes entre 0,19 et 0,35, requêtes hors sujet
(« pokemon », « football », « recette de crêpes »…) entre 0,40 et 0,43 :
`python -m scripts.measure_search_distances --relevant "question 1" "question 2"`.

`POST /search` (jeton Bearer) : `{"query": "...", "allowedEspaceIds": [...],
"espaceId": "... (optionnel)", "limit": 10}` (1 à 20) renvoie
`{"results": [...]}`, au même format que `references` du chat.
## Citations

Les passages sont numérotés `[1]`, `[2]`… dans le contexte, et le modèle doit citer
après chaque affirmation le ou les numéros qui la justifient. Après génération :

- seules les références réellement citées sont renvoyées, renumérotées dans l'ordre
  de leur première citation (le texte est réécrit en conséquence) ;
- un marqueur qui ne renvoie à aucun passage fourni est retiré ;
- une réponse sans aucune citation valide n'est pas diffusée : la formule
  d'incertitude la remplace.

## Recevoir un document à indexer

NestJS envoie un `POST /internal/resources` (en-tête `Authorization: Bearer <jeton>`)
avec le lien Supabase du fichier. FastAPI enregistre la demande, répond `202`, puis le
worker la récupère dans la file et indexe le fichier en arrière-plan.

```json
{
  "resourceId": "3136fc2f-cbc4-40df-a13c-d9aab176f22b",
  "espaceId": "b64a6339-82a9-4caa-a43f-7e369c209c82",
  "url": "https://xxx.supabase.co/storage/v1/object/sign/documents/a.pdf?token=...",
  "version": 1,
  "mimeType": "application/pdf",
  "nom": "a.pdf"
}
```

- `resourceId`, `espaceId`, `url` : obligatoires. Les champs inconnus sont ignorés.
- `nom` : nom du fichier (optionnel, 255 caractères max), conservé en base et renvoyé
  dans `references[].nom` du chat.
- `version` : version du **document** (entier >= 1, `1` par défaut). Avec
  `resourceId`, elle identifie la demande ; elle est stockée avec chaque passage
  pour les citations.
- `mimeType` : type du fichier, optionnel. Sinon le worker le déduit de l'extension
  du chemin de l'URL (jamais des paramètres).

Réponse `202` : `{"resourceId": "...", "version": 1, "status": "accepted" | "duplicate"}`.

**Idempotence.** Un second envoi du même `resourceId` et de la même `version` est
un `duplicate` ignoré, même avec un nouveau lien. Si l'`espaceId` diffère, c'est un
`409` (les droits d'accès ne doivent pas rester périmés en silence).

**Lien.** URL signée ou publique de Supabase Storage : le fichier est téléchargé sans
identifiant. Une URL signée doit rester valide assez longtemps pour couvrir les
tentatives du worker (prévoir au moins une heure). Un bucket privé avec une URL non
signée est refusé par Supabase (400/404) : l'échec est alors définitif et le message
dit que le lien est peut-être expiré ou privé.

**Sécurité du téléchargement.** Pour que ce service ne puisse pas être détourné vers
le réseau interne : HTTPS uniquement, hôte égal à celui de `APP_SUPABASE_URL`, chemin
sous `/storage/v1/object/`, port 443, sans identifiants dans l'URL, hôte résolu vers
une adresse publique, aucune redirection suivie, fichier limité à 50 Mo. Le jeton
du lien n'est jamais écrit dans les erreurs ni dans `document.storage_key` (seul le
lien sans paramètres y est conservé).

Codes de retour pour NestJS :

- `202` : demande enregistrée ou doublon ; ne pas renvoyer.
- `401`, `409`, `422` : erreurs définitives, ne pas réessayer à l'identique (`422` :
  corps invalide ou lien non autorisé).
- `5xx` / erreur réseau : réessayer sans risque grâce à l'idempotence.

La table `resource_event_inbox` sert de file d'attente (elle garde son ancien nom pour
éviter une migration). Les demandes créées avec l'ancien format (`storageKey`) sont
marquées `failed` par le worker : les renvoyer avec un lien.

## État de traitement des documents

`POST /internal/resources/statuses` (jeton Bearer) avec `{"resourceIds": [...]}` (1 à 200)
renvoie l'état de la dernière demande de chaque ressource :
`{"statuses": {"<id>": {"status": "indexed", "version": 2, "attempts": 1, "error": null}}}`.

| status | Sens |
| --- | --- |
| `pending` | reçu, en attente du worker |
| `processing` | téléchargement, OCR, découpage et vectorisation en cours |
| `indexed` | disponible pour le chat |
| `failed` | échec définitif ou après 5 tentatives (`error` : les 300 premiers caractères) |
| `deleted` | retiré de l'index |
| `unknown` | jamais reçu |

## Retirer un document de l'index

Quand NestJS supprime une ressource, il appelle `DELETE /internal/resources/{resourceId}`
(même jeton Bearer). Le service répond `204`, et l'appel est idempotent :

- la ressource est inscrite dans `deleted_resource` ; la recherche du chat exclut
  toujours ses passages, même si une indexation en cours les réécrit ensuite ;
- ses demandes d'indexation encore `pending` passent à `failed` ;
- ses lignes `document` et `chunk` sont supprimées.

Appliquer la migration `0007_add_deleted_resource` (`alembic upgrade head`).

## Indexation dans le processus API

Avec `APP_RUN_WORKER_IN_API=true`, l'API démarre automatiquement la boucle
d'indexation au lancement. Quand NestJS envoie le lien, l'API l'enregistre dans la
file PostgreSQL (`resource_event_inbox`), répond `202`, puis le worker intégré
télécharge le fichier, l'indexe et réutilise le pool de connexions de l'API.
Il n'est alors pas nécessaire de lancer une seconde instance du worker.

```powershell
uvicorn app.main:app
```

Le worker intégré est désactivé si `APP_RUN_WORKER_IN_API` n'est pas activé.
Dans ce cas, l'ancien lancement autonome reste disponible :

```powershell
python -m app.document.infrastructure.worker
```

Le worker télécharge le fichier, lit les PDF et les images (PNG, JPEG, WebP ; pages
scannées et images par OCR), découpe le texte en passages qui se chevauchent, calcule
un embedding par passage et remplace dans une transaction les lignes de `document` et
`chunk`. Une demande est tentée jusqu'à cinq fois avec un délai croissant, puis reste
`failed` pour inspection. Une demande restée en `processing` après un plantage est
reprise au bout de 30 minutes.

À l'arrêt de l'API, la boucle intégrée est annulée proprement avant la fermeture du
pool de connexions. Si la boucle s'arrête sur une erreur temporaire, elle redémarre
après cinq secondes.

Les erreurs qui se reproduiraient à l'identique (lien refusé ou expiré, fichier trop
gros, type non pris en charge, PDF corrompu ou chiffré, aucun texte extrait) passent
directement à `failed`, sans les cinq tentatives. Les erreurs temporaires (réseau,
`429`, `5xx`, base de données) sont réessayées.

## Extraction du texte et coordonnées

Chaque passage garde sa zone sur la page dans `chunk.boxes` (JSONB), pour le
surlignage des citations : une liste de rectangles `[gauche, haut, droite, bas]`,
un par ligne, **en proportion de la page** (0 à 1, origine en haut à gauche).
Pour dessiner sur un affichage de `W x H` pixels : `x = gauche * W`,
`y = haut * H`. `boxes` vaut `NULL` quand les positions sont inconnues (page
PDF tournée, texte natif à encodage inhabituel). L'extracteur lit le texte
natif des PDF avec PDFium ; les pages scannées et les images passent par l'OCR
(voir ci-dessous), avec la zone de chaque ligne.

Appliquer la migration `0004_chunk_boxes` (`alembic upgrade head`). Les documents
déjà indexés n'ont pas de coordonnées tant qu'ils ne sont pas réindexés.

## OCR (PDF scannés et images)

Une page PDF est envoyée à l'OCR quand son texte natif fait moins de 10 caractères.
Un fichier PNG, JPEG, HEIC (photo d'iPhone), HEIF ou WebP est lu directement, sans conversion. L'OCR utilise l'API **Gemini**
(`generateContent`, REST direct) avec la même clé que les embeddings : la page,
extraite en PDF d'une seule page, est transmise en base64 et le modèle renvoie le
texte seul. Le texte obtenu suit ensuite le même chemin que le texte natif
(passages, embeddings, `chunk`).

- `APP_OCR_MODEL` : modèle multimodal, `gemini-3.8-flash` par défaut.
- L'OCR renvoie aussi la zone de chaque ligne (`box_2d` en millièmes de la page, réponse JSON
  structurée) : les passages des pages scannées et des images ont donc des `boxes` pour le
  surlignage. Si la réponse structurée est inexploitable, le texte seul est gardé, sans zones.
- Au plus 50 pages scannées par document ; au-delà, échec définitif. Les pages sont
  lues une par une ; sur 429, même attente que pour les embeddings. Si une erreur
  temporaire survient en cours de document, la demande est retentée en entier.
- Le contenu envoyé à Google est soumis aux mêmes conditions d'utilisation que pour
  les embeddings : à lire avant d'indexer des documents sensibles.
- Le texte lu par un modèle peut contenir des erreurs de transcription.

## Langue

À l'indexation, la langue du document est détectée (mots-outils du français et de
l'anglais, sans dépendance) et stockée dans `document.langue` : `fr`, `en` ou `und`
(indéterminée, texte trop court ou ambigu). Migration `0009_add_document_language`.

## Embeddings

Chaque passage reçoit un vecteur de **1536 dimensions**, stocké dans
`chunk.embedding` (pgvector, index HNSW en distance cosinus). Le worker appelle
l'API **Gemini** (`gemini-embedding-001`) en REST direct, sans SDK, par lots de
20 passages, avec le type de tâche `RETRIEVAL_DOCUMENT` et la dimension réduite à
1536 pour correspondre à la base.

Réglages dans `.env` :

- `APP_GEMINI_API_KEY` : clé API, gratuite sur Google AI Studio
  (https://aistudio.google.com/apikey). Obligatoire pour le worker, qui la teste au
  démarrage et s'arrête si elle est invalide.
- `APP_EMBEDDING_MODEL` : `gemini-embedding-001` par défaut.

Le palier gratuit a des limites par minute et par jour. Sur une réponse 429, le
worker attend (en-tête `Retry-After`, sinon 20 s) et renvoie le même lot, jusqu'à
6 fois ; au-delà, la demande est retentée plus tard avec un délai croissant. Les
limites exactes sont à vérifier dans la console Google AI Studio : un gros PDF
s'indexe lentement. Les conditions d'utilisation du palier gratuit s'appliquent
aux textes envoyés : à lire avant d'indexer des documents sensibles.

Un autre modèle ou fournisseur doit produire exactement 1536 dimensions, sinon
la demande échoue immédiatement avec un message explicite ; une autre dimension
demande une nouvelle migration et la réindexation des documents.

Pour la recherche, la question de l'utilisateur devra être vectorisée avec le type
de tâche `RETRIEVAL_QUERY` (et non `RETRIEVAL_DOCUMENT`) : l'adaptateur actuel ne
gère que les documents.

La migration `0005_chunk_embedding` active l'extension `vector` et crée la colonne
et l'index. Sur Supabase, l'extension est disponible ; sur un PostgreSQL local,
installer pgvector (image Docker `pgvector/pgvector`). Les documents déjà indexés
n'ont pas de vecteur tant qu'ils ne sont pas réindexés.

Tests : `python -m pytest`

