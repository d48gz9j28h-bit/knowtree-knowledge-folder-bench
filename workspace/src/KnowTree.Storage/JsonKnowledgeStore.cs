using System.Text.Json;
using KnowTree.Domain;

namespace KnowTree.Storage;

/// <summary>
/// File-backed store for the knowledge tree. One process owns the directory:
/// folders.json holds the folder tree, documents.json the documents, permissions.json
/// the default permission and the per-folder rules. The seed files are copied into
/// the data directory on first start when a data file does not exist yet.
/// </summary>
public class JsonKnowledgeStore
{
    private readonly object _gate = new();
    private readonly string _dataDir;
    private readonly string _seedDir;
    private readonly string _foldersPath;
    private readonly string _documentsPath;
    private readonly string _permissionsPath;
    private List<Folder> _folders = new();
    private List<Document> _documents = new();
    private PermissionConfig _permissions = new();

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        WriteIndented = true,
    };

    public JsonKnowledgeStore(string dataDir, string seedDir)
    {
        _dataDir = dataDir;
        _seedDir = seedDir;
        Directory.CreateDirectory(dataDir);
        _foldersPath = Path.Combine(dataDir, "folders.json");
        _documentsPath = Path.Combine(dataDir, "documents.json");
        _permissionsPath = Path.Combine(dataDir, "permissions.json");

        CopySeedIfMissing("folders.seed.json", _foldersPath);
        CopySeedIfMissing("documents.seed.json", _documentsPath);
        CopySeedIfMissing("permissions.seed.json", _permissionsPath);

        _folders = JsonSerializer.Deserialize<List<Folder>>(File.ReadAllText(_foldersPath), JsonOpts) ?? new();
        _documents = JsonSerializer.Deserialize<List<Document>>(File.ReadAllText(_documentsPath), JsonOpts) ?? new();
        _permissions = JsonSerializer.Deserialize<PermissionConfig>(File.ReadAllText(_permissionsPath), JsonOpts) ?? new();
    }

    private void CopySeedIfMissing(string seedName, string targetPath)
    {
        if (File.Exists(targetPath)) return;
        var sourcePath = Path.Combine(_seedDir, seedName);
        File.Copy(sourcePath, targetPath, true);
    }

    private Folder? Find(string? id) => _folders.FirstOrDefault(f => f.Id == id);

    // ---- folders ----

    public FolderListResponse List()
    {
        lock (_gate)
        {
            var items = _folders.Select(f => SummaryOf(f)).ToList();
            items.Sort((a, b) => string.CompareOrdinal(a.Path, b.Path));
            return new FolderListResponse
            {
                Total = items.Count,
                DocumentTotal = _documents.Count,
                Folders = items,
            };
        }
    }

    private FolderSummary SummaryOf(Folder f) => new()
    {
        Id = f.Id,
        Name = f.Name,
        ParentId = f.ParentId,
        Depth = DepthOf(f),
        Path = PathOf(f),
        DocCount = f.DocCount,
        PermissionSourceId = f.PermissionSourceId,
    };

    private int DepthOf(Folder folder)
    {
        if (folder.ParentId is null) return 1;
        return 1 + DepthOf(Find(folder.ParentId)!);
    }

    private string PathOf(Folder folder)
    {
        if (folder.ParentId is null) return folder.Name;
        return PathOf(Find(folder.ParentId)!) + " / " + folder.Name;
    }

    /// <summary>Sets the new parent and persists the tree.</summary>
    public MoveResult Move(string folderId, string? targetParentId)
    {
        lock (_gate)
        {
            var folder = Find(folderId);
            if (folder is null)
            {
                return new MoveResult { Ok = false, Status = 404, Error = "not_found", Message = "文件夹不存在" };
            }
            folder.ParentId = targetParentId;
            Persist();
            return new MoveResult { Ok = true, FolderId = folderId, ParentId = targetParentId };
        }
    }

    // ---- documents ----

    public FolderDocumentsResponse? DocumentsIn(string folderId)
    {
        lock (_gate)
        {
            if (Find(folderId) is null) return null;
            var docs = _documents
                .Where(d => d.FolderId == folderId)
                .OrderBy(d => d.Id)
                .Select(d => new DocumentSummary { Id = d.Id, Title = d.Title, FolderId = d.FolderId })
                .ToList();
            return new FolderDocumentsResponse { FolderId = folderId, Count = docs.Count, Documents = docs };
        }
    }

    public Document? GetDocument(string documentId)
    {
        lock (_gate)
        {
            return _documents.FirstOrDefault(d => d.Id == documentId);
        }
    }

    public List<DocumentSummary> AllDocuments()
    {
        lock (_gate)
        {
            return _documents
                .OrderBy(d => d.Id)
                .Select(d => new DocumentSummary { Id = d.Id, Title = d.Title, FolderId = d.FolderId })
                .ToList();
        }
    }

    // ---- permissions ----

    public PermissionView? Permissions(string folderId)
    {
        lock (_gate)
        {
            var folder = Find(folderId);
            if (folder is null) return null;
            return PermissionViewOf(folder);
        }
    }

    private PermissionView PermissionViewOf(Folder folder)
    {
        var explicitRule = _permissions.Rules.FirstOrDefault(r => r.FolderId == folder.Id);
        // Effective permission is read from the cached source folder stored on the folder.
        var sourceId = folder.PermissionSourceId;
        var sourceRule = sourceId is null
            ? null
            : _permissions.Rules.FirstOrDefault(r => r.FolderId == sourceId);
        var effective = sourceRule ?? _permissions.Default;
        return new PermissionView
        {
            FolderId = folder.Id,
            Explicit = explicitRule is null ? null : CloneRule(explicitRule),
            Effective = CloneRule(effective, sourceRule is null ? null : sourceId),
            SourceFolderId = sourceRule is null ? null : sourceId,
            Source = explicitRule is not null ? "explicit" : (sourceRule is null ? "default" : "inherited"),
        };
    }

    /// <summary>Sets or clears the rule directly attached to a folder.</summary>
    public PermissionView? SetPermission(string folderId, PermissionUpdate update)
    {
        lock (_gate)
        {
            var folder = Find(folderId);
            if (folder is null) return null;
            var existing = _permissions.Rules.FirstOrDefault(r => r.FolderId == folderId);
            if (update.Clear)
            {
                if (existing is not null) _permissions.Rules.Remove(existing);
            }
            else
            {
                var rule = existing ?? new PermissionRule { FolderId = folderId };
                if (!string.IsNullOrWhiteSpace(update.Visibility)) rule.Visibility = update.Visibility!;
                if (update.Roles is not null) rule.Roles = update.Roles;
                if (existing is null) _permissions.Rules.Add(rule);
            }
            RefreshPermissionSources();
            Persist();
            return PermissionViewOf(folder);
        }
    }

    /// <summary>Recomputes the cached permission source of every folder along the current tree.</summary>
    private void RefreshPermissionSources()
    {
        foreach (var folder in _folders)
        {
            string? source = null;
            var current = folder;
            while (current is not null)
            {
                if (_permissions.Rules.Any(r => r.FolderId == current.Id))
                {
                    source = current.Id;
                    break;
                }
                current = current.ParentId is null ? null : Find(current.ParentId);
            }
            folder.PermissionSourceId = source;
        }
    }

    private static PermissionRule CloneRule(PermissionRule rule, string? folderId = null) => new()
    {
        FolderId = folderId ?? rule.FolderId,
        Visibility = rule.Visibility,
        Roles = rule.Roles.ToList(),
    };

    // ---- persistence ----

    private void Persist()
    {
        File.WriteAllText(_foldersPath, JsonSerializer.Serialize(_folders, JsonOpts));
        File.WriteAllText(_documentsPath, JsonSerializer.Serialize(_documents, JsonOpts));
        File.WriteAllText(_permissionsPath, JsonSerializer.Serialize(_permissions, JsonOpts));
    }
}