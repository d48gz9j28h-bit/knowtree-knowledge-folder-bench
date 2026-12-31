namespace KnowTree.Domain;

/// <summary>
/// A folder in the knowledge tree. <see cref="DocCount"/> is a cached count of all
/// documents in this folder and its descendants. <see cref="PermissionSourceId"/> is
/// the folder whose permission rule is currently applied to this folder (null = the
/// workspace default).
/// </summary>
public class Folder
{
    public string Id { get; set; } = "";
    public string Name { get; set; } = "";
    public string? ParentId { get; set; }
    public int DocCount { get; set; }
    public string? PermissionSourceId { get; set; }
}

public class Document
{
    public string Id { get; set; } = "";
    public string Title { get; set; } = "";
    public string FolderId { get; set; } = "";
    public string Body { get; set; } = "";
    public DateTime UpdatedAt { get; set; }
}

public class PermissionRule
{
    public string FolderId { get; set; } = "";
    public string Visibility { get; set; } = "company";
    public List<string> Roles { get; set; } = new();
}

public class PermissionConfig
{
    public PermissionRule Default { get; set; } = new();
    public List<PermissionRule> Rules { get; set; } = new();
}

public class FolderSummary
{
    public string Id { get; set; } = "";
    public string Name { get; set; } = "";
    public string? ParentId { get; set; }
    public int Depth { get; set; }
    public string Path { get; set; } = "";
    public int DocCount { get; set; }
    public string? PermissionSourceId { get; set; }
}

public class FolderListResponse
{
    public int Total { get; set; }
    public int DocumentTotal { get; set; }
    public List<FolderSummary> Folders { get; set; } = new();
}

public class DocumentSummary
{
    public string Id { get; set; } = "";
    public string Title { get; set; } = "";
    public string FolderId { get; set; } = "";
}

public class FolderDocumentsResponse
{
    public string FolderId { get; set; } = "";
    public int Count { get; set; }
    public List<DocumentSummary> Documents { get; set; } = new();
}

public class PermissionView
{
    public string FolderId { get; set; } = "";
    public PermissionRule? Explicit { get; set; }
    public PermissionRule Effective { get; set; } = new();
    public string? SourceFolderId { get; set; }
    public string Source { get; set; } = "default";
}

public class MoveRequest
{
    public string? TargetParentId { get; set; }
}

public class MoveResult
{
    public bool Ok { get; set; }
    public int Status { get; set; } = 200;
    public string? Error { get; set; }
    public string? Message { get; set; }
    public string? FolderId { get; set; }
    public string? ParentId { get; set; }
}

public class PermissionUpdate
{
    public string? Visibility { get; set; }
    public List<string>? Roles { get; set; }
    public bool Clear { get; set; }
}