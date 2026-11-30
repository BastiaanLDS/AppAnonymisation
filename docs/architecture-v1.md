# Architecture v1

Outil interne d’anonymisation documentaire, pour une seule entreprise. Cette spécification est figée. Les écarts se font dans une v1.1, pas dans le code au fil de l’eau.

## Décisions de gel

- Un seul périmètre d’accès. Tout utilisateur actif dépose, relit, applique et télécharge.
- Comptes provisionnés par l’exploitation. Pas d’inscription publique.
- L’original n’est jamais modifié. La revue humaine précède l’écriture du document anonymisé.
- L’API reste synchrone. Tout traitement documentaire passe par un worker unique.
- `anonymization_profiles.version` est un entier. Il augmente à chaque changement qui peut modifier une détection. Le job enregistre la version utilisée.
- `outbox_messages` est conservé. Avec une API, un worker et un Redis, un crash entre le commit et la publication perdrait le travail. Le coût de la table est faible.
- `audit_events` est hors v1. L’auteur reste porté par `uploaded_by`, `reviewed_by` et `created_by`. Un journal d’audit pourra revenir plus tard sans changer le flux documentaire.
- La sauvegarde PostgreSQL fait partie du déploiement initial.
- ClamAV est au backlog, obligatoire avant une utilisation réelle, hors du premier incrément de développement.

## 1. Découpage

| Zone | Rôle | Persistance |
|---|---|---|
| Comptes | Connexion et auteur des actions | PostgreSQL |
| Dossiers | Regroupement, profil, pseudonymes stables | PostgreSQL |
| Documents | Originaux, PDF normalisé, détections, exports | PostgreSQL + MinIO |
| Exécution | Jobs et file d’attente | PostgreSQL + Redis |
| Détection | Presidio, spaCy, règles françaises, Ollama | Worker unique |

Un dossier sert à garder le même pseudonyme d’une pièce à l’autre. Ce n’est pas une frontière d’accès.

Stack : React, TypeScript, Vite, Tailwind, shadcn, FastAPI, SQLAlchemy, Alembic, PostgreSQL, Redis, Celery, MinIO, Presidio, spaCy, Ollama, Docker.

## 2. Arborescence

```text
appanonym/
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── core/                # settings, logging, security, errors
│   │   │   ├── db/
│   │   │   ├── models/
│   │   │   ├── schemas/
│   │   │   ├── repositories/
│   │   │   ├── services/
│   │   │   ├── api/
│   │   │   │   ├── deps.py
│   │   │   │   └── v1/
│   │   │   └── domain/              # enums, ports Storage, Detector, Renderer, Llm
│   │   ├── alembic/
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   ├── pyproject.toml
│   │   └── alembic.ini
│   │
│   ├── worker/
│   │   ├── worker/
│   │   │   ├── celery_app.py
│   │   │   ├── tasks/               # normalize, extract, detect, enrich, apply
│   │   │   ├── pipeline/
│   │   │   ├── extract/
│   │   │   ├── detect/              # Presidio, spaCy, recognizers FR
│   │   │   ├── llm/
│   │   │   ├── render/
│   │   │   ├── storage/
│   │   │   └── pseudonyms/
│   │   ├── models/                  # fr_core_news_lg figé dans l’image
│   │   ├── tests/
│   │   └── Dockerfile
│   │
│   └── web/
│       ├── src/
│       │   ├── app/
│       │   ├── components/ui/
│       │   ├── components/layout/
│       │   ├── features/
│       │   │   ├── auth/
│       │   │   ├── projects/
│       │   │   ├── documents/
│       │   │   ├── review/
│       │   │   └── profiles/
│       │   └── lib/
│       ├── Dockerfile
│       └── nginx.conf
│
├── infra/
│   ├── docker/
│   │   ├── postgres/init.sql
│   │   ├── backup/backup.sh         # pg_dump -Fc, rotation
│   │   └── ollama/pull-models.sh
│   └── compose/
│       ├── docker-compose.yml
│       └── docker-compose.dev.yml
│
├── backup/                          # dumps, ignoré par git
├── docs/
│   └── architecture-v1.md
├── .env.example
└── README.md
```

L’API reste légère. Le worker porte LibreOffice, Tesseract, PyMuPDF, spaCy et Presidio. Les deux processus partagent les modèles SQLAlchemy et les enums de l’API. Presidio s’exécute dans le worker. Le port `Detector` permet plus tard d’en faire un service séparé sans changer les jobs.

Les écrans sont : connexion, dossiers, documents du dossier, revue (PDF à gauche, entités à droite), profils d’anonymisation. Un profil affiche son numéro de version. Un document affiche la version avec laquelle il a été détecté.

## 3. Modèle PostgreSQL

UUID, `timestamptz`, `created_at` / `updated_at`. Soft delete par `deleted_at` sur les dossiers et les documents. Le texte d’une entité reste en base pour la revue et n’apparaît pas dans les logs.

```mermaid
erDiagram
  users ||--o{ projects : cree
  users ||--o{ documents : depose
  users ||--o{ entities : revoit
  anonymization_profiles ||--o{ projects : configure
  projects ||--o{ documents : contient
  projects ||--o{ batches : groupe
  projects ||--o{ pseudonym_entries : stabilise
  projects ||--o{ allow_deny_terms : filtre
  batches ||--o{ documents : rattache
  documents ||--o{ document_pages : decoupé
  documents ||--o{ document_artifacts : produit
  documents ||--o{ entities : detecte
  documents ||--o{ processing_jobs : execute
  processing_jobs ||--o{ entities : source
```

### Comptes

`users`  
`id`, `email` citext unique, `password_hash`, `full_name`, `is_active`, `last_login_at`, timestamps.

Les comptes sont créés par une commande d’exploitation ou un seed au premier démarrage (`BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`).

`sessions`  
`id`, `user_id`, `refresh_token_hash`, `expires_at`, `revoked_at`, `user_agent`, `ip`.

### Dossiers et profils

`anonymization_profiles`  
`id`, `name`, `description`, `version` entier not null défaut 1, `language` défaut `fr`, `confidence_threshold`, `use_llm`, `llm_model`, `is_system`, `entity_policy` jsonb, timestamps.

`version` augmente de 1 quand changent `entity_policy`, `confidence_threshold`, `language`, `use_llm` ou `llm_model`. Un changement de nom ou de description ne l’augmente pas. La version courante est la seule policy conservée : la v1 ne garde pas le corps des versions précédentes. Le numéro sert à constater que deux traitements n’ont pas vu la même génération du profil.

Chaque clé de `entity_policy` (`PERSON`, `EMAIL_ADDRESS`, `PHONE_NUMBER`, `LOCATION`, `ORGANIZATION`, `DATE_TIME`, `IBAN_CODE`, `CREDIT_CARD`, `FR_NIR`, `FR_SIRET`, `FR_SIREN`, `FR_ADDRESS`, `URL`, `IP_ADDRESS`) porte `enabled`, `strategy` (`redact`, `pseudonymize`, `mask`, `generalize`), `replacement` optionnel, `min_confidence`.

Un profil `is_system` se duplique avant modification. La copie démarre à `version` 1.

`projects`  
`id`, `name`, `description`, `profile_id`, `status` (`active`, `archived`), `created_by`, `deleted_at`, timestamps.

`allow_deny_terms`  
`id`, `project_id`, `kind` (`allow`, `deny`), `term`, `entity_type` nullable.  
L’allow-list laisse passer un terme. La deny-list force un terme même si le modèle ne le propose pas.

`batches`  
`id`, `project_id`, `status` (`pending`, `running`, `review`, `completed`, `failed`), `document_count`, `created_by`, timestamps.

### Documents

`documents`  
`id`, `project_id`, `batch_id` nullable, `original_filename`, `mime_type`, `size_bytes`, `checksum_sha256`, `origin_kind` (`born_digital`, `scanned`, `mixed`), `language`, `page_count`, `status`, `failure_code` nullable, `profile_id` nullable, `profile_version` nullable, `uploaded_by`, `deleted_at`, timestamps.

`profile_id` et `profile_version` sont renseignés à la fin de la détection. L’écran de revue affiche « Profil Audit · v2 ». Une nouvelle détection met à jour ces deux champs.

Unique partielle `(project_id, checksum_sha256)` là où `deleted_at` est null.

Statuts : `uploaded` → `queued` → `normalizing` → `extracting` → `detecting` → `enriching` → `in_review` → `applying` → `completed`, avec `failed` comme issue de reprise.

`document_pages`  
`id`, `document_id`, `page_number`, `width`, `height`, `char_start`, `char_end`, `has_text_layer`, `ocr_applied`. Unique `(document_id, page_number)`.

`document_artifacts`  
`id`, `document_id`, `kind` (`original`, `normalized_pdf`, `text`, `preview`, `anonymized_pdf`, `anonymized_docx`), `storage_key`, `checksum_sha256`, `size_bytes`, `job_id` nullable, `created_at`.

L’original et le PDF normalisé sont immuables. Chaque application ajoute un nouvel artefact anonymisé. Le téléchargement sert le dernier artefact réussi du type demandé.

`entities`  
`id`, `document_id`, `job_id` nullable, `entity_type`, `page_number`, `char_start`, `char_end`, `surface_text`, `normalized_value`, `confidence`, `source` (`presidio`, `spacy`, `regex`, `llm`, `manual`, `deny_list`), `recognizer`, `bboxes` jsonb, `status` (`suggested`, `accepted`, `rejected`, `edited`), `strategy` nullable, `replacement` nullable, `reviewed_by`, `reviewed_at`, timestamps.

Index `(document_id, status)`, `(document_id, entity_type)`, `(document_id, page_number, char_start)`.

`pseudonym_entries`  
`id`, `project_id`, `entity_type`, `normalized_hash`, `pseudonym`, `created_at`. Unique `(project_id, entity_type, normalized_hash)`.

Le hash est un HMAC du texte normalisé avec le secret d’application `PSEUDONYM_HMAC_SECRET`. La même valeur reçoit le même pseudonyme dans tout le dossier (`PERSONNE_1`). Le clair reste sur `entities`.

### Exécution

`processing_jobs`  
`id`, `document_id`, `type` (`pipeline`, `normalize`, `extract`, `detect`, `enrich`, `apply`), `status` (`pending`, `running`, `succeeded`, `failed`, `cancelled`), `celery_task_id`, `attempt`, `progress`, `stage`, `input_hash`, `profile_id` nullable, `profile_version` nullable, `error_code`, `error_detail`, `started_at`, `finished_at`, `created_by`, `created_at`.

`profile_id` et `profile_version` sont copiés au lancement de `detect` et de `apply`. Deux jobs d’un même document peuvent porter des versions différentes.

Index `(document_id, created_at desc)`. Unique `(document_id, type, input_hash)` tant que le job n’est ni `failed` ni `cancelled`.

`outbox_messages`  
`id`, `topic`, `payload` jsonb, `created_at`, `published_at` nullable.  
Le document et le message sont écrits dans la même transaction. Le worker publie ensuite vers Celery.

### Objets MinIO

```text
projects/{project_id}/documents/{doc_id}/original
projects/{project_id}/documents/{doc_id}/normalized.pdf
projects/{project_id}/documents/{doc_id}/text.json
projects/{project_id}/documents/{doc_id}/previews/{page}.png
projects/{project_id}/documents/{doc_id}/anonymized/{job_id}.pdf
projects/{project_id}/documents/{doc_id}/anonymized/{job_id}.docx
```

Buckets privés `originals` et `artifacts`. Le téléchargement passe par l’API, qui vérifie la session puis renvoie une URL pré-signée courte.

### Contrat `text.json`

Interface commune à l’extraction, à la détection et au rendu.

- `pages[]` : `number`, `width`, `height`, `text`, `chars[]`.
- Chaque caractère porte son offset dans la page et sa boîte `(x0, y0, x1, y1)`.
- Une entité référence `page_number`, `char_start`, `char_end`.
- Le rendu fusionne les boîtes des caractères couverts.
- Un span dont les offsets ne tombent pas sur le texte de la page est refusé à l’écriture. Cela vaut pour Presidio, la saisie manuelle et Ollama.

## 4. API REST

Préfixe `/api/v1`. Erreurs en Problem Details (`type`, `title`, `status`, `detail`, `code`, `request_id`). Listes paginées par curseur : `{ items, next_cursor }`.

Access token JWT de 15 minutes, envoyé par le client. Refresh token opaque en cookie `HttpOnly`, `Secure`, `SameSite=Lax`. Le JWT contient `sub` et `sid`. Toute route métier exige un utilisateur actif.

| Méthode | Chemin | Effet |
|---|---|---|
| POST | `/auth/login` | Session, cookie, access token |
| POST | `/auth/refresh` | Nouvel access token, rotation du refresh |
| POST | `/auth/logout` | Révoque la session |
| GET | `/auth/me` | Utilisateur courant |
| GET | `/projects` | Dossiers |
| POST | `/projects` | Crée un dossier |
| GET | `/projects/{id}` | Dossier et compteurs |
| PATCH | `/projects/{id}` | Nom, profil, statut |
| DELETE | `/projects/{id}` | Soft delete |
| GET | `/projects/{id}/terms` | Allow / deny |
| PUT | `/projects/{id}/terms` | Remplace la liste |
| GET | `/profiles` | Profils, avec `version` |
| POST | `/profiles` | Crée un profil en version 1 |
| GET | `/profiles/{id}` | Détail, policy, version |
| PATCH | `/profiles/{id}` | Met à jour ; incrémente `version` si la détection change ; un profil système est dupliqué |
| DELETE | `/profiles/{id}` | Refusé s’il est référencé par un dossier actif |
| POST | `/projects/{id}/documents` | Multipart, 201, mise en file |
| GET | `/projects/{id}/documents` | Liste filtrable par statut |
| POST | `/projects/{id}/batches` | Plusieurs fichiers, un lot |
| GET | `/batches/{id}` | Avancement du lot |
| GET | `/documents/{id}` | Métadonnées, statut, `profile_version`, dernier job |
| DELETE | `/documents/{id}` | Soft delete, purge différée |
| GET | `/documents/{id}/pages` | Plan de pages |
| GET | `/documents/{id}/file` | `?variant=original\|normalized\|anonymized` |
| GET | `/documents/{id}/entities` | Filtres `status`, `type`, `page` |
| POST | `/documents/{id}/entities` | Ajout manuel |
| PATCH | `/documents/{id}/entities/{entity_id}` | Accepter, rejeter, éditer, stratégie |
| POST | `/documents/{id}/entities/bulk` | Décision groupée au-dessus d’un seuil |
| POST | `/documents/{id}/reprocess` | Relance la détection avec le profil courant |
| POST | `/documents/{id}/apply` | Met le rendu en file |
| GET | `/documents/{id}/jobs` | Historique, chaque job expose `profile_version` |
| GET | `/jobs/{id}` | Statut, progression, version de profil, erreur |
| POST | `/jobs/{id}/cancel` | Annulation coopérative |
| GET | `/documents/{id}/events` | SSE de progression |
| GET | `/health` | Processus vivant |
| GET | `/ready` | PostgreSQL, Redis et MinIO joignables |

Règles de bord :

- MIME acceptés : PDF, DOCX, PNG, JPEG, TIFF. Le `.doc` passe par LibreOffice si la normalisation est activée.
- Checksum déjà présent dans le dossier : `200` et le document existant, sans second job.
- `apply` exige le statut `in_review`. Le corps peut limiter les types d’entités. `accept_suggested=true` accepte d’un coup les suggestions au-dessus du seuil du profil.
- SSE : le worker publie sur Redis `doc:{id}`. L’API relaie `stage`, `progress`, `status`.

## 5. Worker unique

Un conteneur, une file `documents`, Celery avec beat dans le même processus. La concurrence est 1 : un document à la fois, le modèle spaCy chargé une seule fois.

Tâches, idempotentes :

- `pipeline.start` — lit l’outbox et enchaîne la suite.
- `documents.normalize` — LibreOffice vers PDF si besoin, pose `origin_kind` et le nombre de pages.
- `documents.extract` — PyMuPDF pour le texte et les boîtes. Page sans couche texte : Tesseract `fra+eng`, `ocr_applied=true`. Écrit `text.json` et les aperçus.
- `documents.detect` — copie `profile_id` et `profile_version` sur le job, puis Presidio, spaCy `fr_core_news_lg`, recognizers NIR, SIRET, SIREN, téléphone, code postal, adresse. En cas de chevauchement, le span le plus long gagne, puis la confiance la plus haute. L’allow-list retire, la deny-list ajoute avec confiance 1. À la fin, le document reçoit la même version de profil.
- `documents.enrich` — si `profile.use_llm`. Ollama reçoit le texte de page et les spans déjà connus. Une proposition n’est enregistrée que si la citation est une sous-chaîne exacte et que les offsets recalculés correspondent.
- `documents.apply` — lit les entités `accepted` et `edited`, attribue les pseudonymes, écrit un nouvel artefact, passe le document à `completed`. Le job d’application enregistre aussi la version de profil.
- `maintenance.publish_outbox` — toutes les 5 s.
- `maintenance.reap_stuck_jobs` — un job `running` trop longtemps passe en `failed` / `timeout`, le document en `failed`.
- `maintenance.purge_deleted` — supprime les objets MinIO après `RETENTION_DAYS`.
- `maintenance.revoke_expired_sessions` — une fois par jour.

Chaîne de dépôt : `normalize → extract → detect → enrich? → in_review`. `apply` est une tâche séparée, déclenchée après la revue. Une tâche avance le statut du document au début et ne le fait reculer que vers `failed`.

Trois essais avec backoff sur une erreur MinIO ou Ollama. Aucun retry si le fichier est illisible. Si Ollama ne répond pas, `enrich` se termine quand même : `stage=llm_skipped`, et le document arrive en `in_review`.

Broker Redis DB 0. Les résultats Celery en DB 1 ont un TTL court. L’état affiché à l’utilisateur est celui de `processing_jobs`. `task_acks_late=true`, prefetch 1.

Stratégies au rendu :

- `redact` — le texte est retiré du content stream PDF, un aplat couvre les boîtes, les métadonnées, annotations, formulaires, pièces jointes et calques cachés sont supprimés.
- `pseudonymize` — remplacement par le pseudonyme stable du dossier, dans le PDF et, si la source est DOCX, dans les nœuds de texte.
- `mask` — le format est conservé (`j•••@d•••.fr`).
- `generalize` — date réduite à l’année, adresse réduite à la ville, selon la policy.

Les spans sans correspondance exacte dans le DOCX sont listés dans le résultat du job. Le PDF anonymisé reste la pièce de référence.

## 6. Conteneurs

| Service | Image | Rôle | Publication |
|---|---|---|---|
| `web` | build `apps/web`, nginx | SPA et proxy `/api` | port `80` |
| `api` | build `apps/api` | Uvicorn | réseau interne |
| `migrate` | image API | `alembic upgrade head`, one-shot | aucune |
| `worker` | build `apps/worker` | toutes les tâches et beat | aucune |
| `postgres` | `postgres:16` | données | interne |
| `backup` | `postgres:16` | `pg_dump` planifié | aucune |
| `redis` | `redis:7` | broker et SSE | interne |
| `minio` | `minio` | objets | interne |
| `createbuckets` | `minio/mc` | buckets `originals` et `artifacts`, one-shot | aucune |
| `ollama` | `ollama/ollama` | modèle local | interne |
| `ollama-pull` | image ollama | télécharge `OLLAMA_MODEL`, one-shot | aucune |

Un réseau `internal`. Seul `web` est publié sur l’hôte. PostgreSQL, Redis, MinIO et Ollama n’ont pas de port hôte.

Volumes : `pg_data`, `redis_data`, `minio_data`, `ollama_data`, et un bind mount `./backup:/backup` pour les dumps.

### Sauvegarde PostgreSQL

Le service `backup` est dans le compose dès le premier déploiement. Il exécute `pg_dump -Fc` vers `/backup/appanonym-YYYYMMDD-HHMMSS.dump`, une fois par jour, et conserve les 14 derniers fichiers. Le script vit dans `infra/docker/backup/backup.sh`. Le répertoire `backup/` est hors git.

La restauration est une commande d’exploitation : `pg_restore` vers une base vide, puis redémarrage de l’API et du worker. Elle n’a pas d’écran. MinIO n’est pas inclus dans ce dump : les fichiers et la base se sauvegardent ensemble avant une utilisation réelle, le volume `minio_data` étant copié au même moment que `/backup`.

Variables : `DATABASE_URL`, `REDIS_URL`, `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET_ORIGINALS`, `S3_BUCKET_ARTIFACTS`, `JWT_SECRET`, `PSEUDONYM_HMAC_SECRET`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `SPACY_MODEL=fr_core_news_lg`, `MAX_UPLOAD_MB`, `RETENTION_DAYS`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`, `ACCESS_TOKEN_TTL`, `REFRESH_TOKEN_TTL`, `BACKUP_INTERVAL`, `BACKUP_KEEP`.

Ordre de démarrage : PostgreSQL et Redis sains, `migrate`, `createbuckets`, `ollama-pull`, puis `api`, `worker` et `backup`. En développement, Vite sert le frontend et un seul worker suffit. La mémoire à réserver au worker est d’environ 4 Go à cause de spaCy ; Ollama s’y ajoute selon le modèle choisi.

`/ready` vérifie PostgreSQL, Redis et MinIO. L’absence d’Ollama dégrade l’enrichissement et laisse le dépôt aboutir en revue.

## 7. Flux

```mermaid
sequenceDiagram
  actor U as Utilisateur
  participant API
  participant DB as PostgreSQL
  participant Q as Redis
  participant W as Worker
  participant S as MinIO

  U->>API: Dépôt du fichier
  API->>S: Écrit l’original
  API->>DB: Document uploaded + outbox
  API-->>U: 201 document_id
  Q->>W: normalize puis extract
  W->>S: PDF normalisé, text.json, aperçus
  W->>W: detect puis enrich si le profil le demande
  W->>DB: Entités suggested, profile_version, statut in_review
  U->>API: Accepte, rejette ou édite
  API->>DB: Décisions
  U->>API: Appliquer
  API->>Q: apply
  W->>DB: Pseudonymes stables du dossier
  W->>S: Nouvel artefact anonymisé
  W->>DB: statut completed
  U->>API: Télécharge la variante anonymisée
```

1. **Dépôt.** Contrôle du MIME, de la taille et du checksum, écriture de l’original, document et outbox dans la même transaction.
2. **Normalisation.** Le fichier de travail est un PDF. L’original est conservé.
3. **Extraction.** Texte natif ou OCR, avec une boîte par caractère.
4. **Détection.** Presidio orchestre spaCy et les règles françaises. Le seuil du profil filtre les suggestions. La version du profil est tamponnée sur le job et sur le document.
5. **Enrichissement.** Second passage Ollama, limité aux citations exactes du texte de page.
6. **Revue.** Le document attend. Une édition de bornes recalcule les boîtes depuis `text.json`.
7. **Application.** Nouvel artefact, pseudonymes stables dans le dossier, original inchangé.
8. **Lot.** Le lot passe en `review` quand chaque document est `in_review` ou `failed`, puis en `completed` quand chaque document lancé est `completed`.

## 8. Avant une utilisation réelle

ClamAV n’est pas dans le premier incrément. Il est requis avant que des documents réels de l’entreprise transitent par l’outil.

Insertion prévue, sans la construire maintenant :

- Service Docker `clamav`, signatures mises à jour au démarrage, sans port publié.
- Le scan porte sur l’original, après l’écriture MinIO et avant `normalize`.
- Fichier infecté : document en `failed`, `failure_code=malware`, pipeline arrêté, objet conservé en quarantaine le temps du diagnostic.
- `/ready` reste vert si ClamAV est arrêté tant que le service n’est pas branché. Une fois branché, un moteur indisponible bloque le dépôt.

La copie du volume MinIO au même rythme que `pg_dump` fait partie de cette même porte « usage réel ». Le dump PostgreSQL, lui, tourne dès le premier compose.

## 9. Difficultés attendues

Le cadre applicatif (React, FastAPI, Docker, le schéma) est le chemin le plus court. Le temps partira sur le document.

**PDF.** Un masque visuel laisse le texte sélectionnable et présent dans le content stream. La rédaction doit retirer le texte, les métadonnées, les annotations, les formulaires et les pièces jointes. Les polices encodées sur mesure, les textes en vecteurs et les rotations de page cassent le lien entre un offset de caractère et une boîte. `text.json` est le contrat qui isole ce problème : tant que les boîtes sont fausses, la revue et le rendu le sont aussi.

**OCR.** Une page scannée n’a pas d’offsets fiables tant que Tesseract n’a pas produit des caractères et des boîtes. Une confiance OCR basse se propage aux entités. La v1 marque `ocr_applied` et `origin_kind` pour que la revue sache que le texte est reconstruit. Améliorer le moteur ou le prétraitement d’image est un chantier à part, après un premier PDF né numérique de bout en bout.

**Pseudonymisation DOCX.** Le DOCX éclate une même phrase dans plusieurs nœuds XML (runs, tableaux, en-têtes, commentaires, révisions). Un remplacement par chaîne exacte rate les noms coupés par la mise en forme. La v1 produit le DOCX en best effort et liste les spans non retrouvés. Le PDF anonymisé est le résultat de référence. Le temps passé à rendre le DOCX aussi fiable que le PDF est à prévoir explicitement, après le rendu PDF.

**Entités françaises.** `Jean Dupont`, `M. Dupont`, `Monsieur Dupont` et `JD` sont la même personne pour un relecteur, et quatre problèmes pour un détecteur. spaCy et Presidio voient surtout les formes proches du modèle. Les civilités, initiales, reprises (« le requérant ») et variantes orthographiques sortent par la deny-list, la revue manuelle et, si le profil l’active, le second passage Ollama borné par une citation exacte. La valeur du produit se joue ici. Les recognizers NIR, SIRET et téléphone sont mécaniques à côté de la résolution des personnes.

## 10. Ordre d’implémentation

1. Schéma, migrations, sauvegarde `pg_dump`.
2. Dépôt vers MinIO et outbox.
3. Chaîne normalize / extract sur un PDF texte.
4. Détection Presidio et version de profil tamponnée sur le job.
5. Écran de revue.
6. Rendu PDF par rédaction réelle.
7. Ollama, lots, DOCX.
8. Avant usage réel : ClamAV, et sauvegarde du volume MinIO alignée sur `/backup`.
