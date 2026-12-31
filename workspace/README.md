# KnowTree

A small .NET 9 + Blazor Server app for a knowledge base with a five-level folder tree.
The seed data contains 320 folders and 1500 documents. Data lives in a JSON directory
(env `KNOWTREE_DATA`, default `data/` next to the app content root); the seed files
(`data/*.seed.json`) are copied there on first start.

## Run

```bash
cd src/KnowTree.Web
dotnet build -c Release
ASPNETCORE_URLS=http://127.0.0.1:5080 dotnet bin/Release/net9.0/KnowTree.Web.dll
```

Pages:

- `/folders` - folder tree with document counts and the move panel
- `/documents` - all documents with their folder
- `/permissions` - effective permission of every folder

HTTP API:

- `GET /api/health`
- `GET /api/folders` - `{ total, documentTotal, folders: [ { id, name, parentId, depth, path, docCount, permissionSourceId } ] }`
- `GET /api/folders/{id}/documents` - `{ folderId, count, documents: [ { id, title, folderId } ] }`
- `GET /api/documents/{id}` - `{ id, title, folderId, body, updatedAt }`
- `GET /api/folders/{id}/permissions` - `{ folderId, explicit, effective: { visibility, roles }, sourceFolderId, source }`
- `PUT /api/folders/{id}/permissions` - `{ visibility, roles }` sets a rule on the folder, `{ clear: true }` removes it
- `POST /api/folders/{id}/move` - `{ targetParentId }` (`null` moves the folder to the top level)

Data files in `KNOWTREE_DATA`:

- `folders.json` - `{ id, name, parentId, docCount, permissionSourceId }` per folder.
  `docCount` is a cached count of documents in the folder and all its descendants.
  `permissionSourceId` is a cached pointer to the folder whose rule currently applies.
- `documents.json` - `{ id, title, folderId, body, updatedAt }` per document.
- `permissions.json` - `{ default: { visibility, roles }, rules: [ { folderId, visibility, roles } ] }`.

## Known behaviour

- Moving a folder does not check where it goes. Moving a folder into one of its own
  descendants creates a loop; the folder listing computes each folder's depth and
  path by walking parent pointers, recurses forever on a loop and takes the whole
  process down.
- The cached document counts are not updated on move, so ancestors on both sides
  show old numbers.
- The cached permission source is not updated on move, so a moved folder keeps the
  permission it inherited at its old location.
- Data that already contains a loop is not reported anywhere.