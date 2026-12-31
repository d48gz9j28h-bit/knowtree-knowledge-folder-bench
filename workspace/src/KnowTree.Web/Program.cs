using KnowTree.Domain;
using KnowTree.Storage;
using KnowTree.Web.Components;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddRazorComponents()
    .AddInteractiveServerComponents();

var dataDir = Environment.GetEnvironmentVariable("KNOWTREE_DATA")
              ?? Path.Combine(builder.Environment.ContentRootPath, "data");
var seedDir = Path.Combine(builder.Environment.ContentRootPath, "data");
builder.Services.AddSingleton(new JsonKnowledgeStore(dataDir, seedDir));

var app = builder.Build();

if (!app.Environment.IsDevelopment())
{
    app.UseExceptionHandler("/Error", createScopeForErrors: true);
}

app.UseAntiforgery();
app.MapStaticAssets();
app.MapRazorComponents<App>()
    .AddInteractiveServerRenderMode();

app.MapGet("/api/health", () => Results.Ok(new { status = "ok" }));

app.MapGet("/api/folders", (JsonKnowledgeStore store) => Results.Ok(store.List()));

app.MapGet("/api/folders/{id}/documents", (string id, JsonKnowledgeStore store) =>
{
    var result = store.DocumentsIn(id);
    return result is null ? Results.NotFound() : Results.Ok(result);
});

app.MapGet("/api/documents/{id}", (string id, JsonKnowledgeStore store) =>
{
    var document = store.GetDocument(id);
    return document is null ? Results.NotFound() : Results.Ok(document);
});

app.MapGet("/api/folders/{id}/permissions", (string id, JsonKnowledgeStore store) =>
{
    var result = store.Permissions(id);
    return result is null ? Results.NotFound() : Results.Ok(result);
});

app.MapPut("/api/folders/{id}/permissions", async (string id, HttpRequest request, JsonKnowledgeStore store) =>
{
    var update = await request.ReadFromJsonAsync<PermissionUpdate>();
    if (update is null) return Results.BadRequest();
    var result = store.SetPermission(id, update);
    return result is null ? Results.NotFound() : Results.Ok(result);
});

app.MapPost("/api/folders/{id}/move", async (string id, HttpRequest request, JsonKnowledgeStore store) =>
{
    var body = await request.ReadFromJsonAsync<MoveRequest>();
    if (body is null) return Results.BadRequest();
    var result = store.Move(id, body.TargetParentId);
    if (!result.Ok)
    {
        return Results.Json(new { error = result.Error, message = result.Message }, statusCode: result.Status);
    }
    return Results.Ok(new { ok = true, folderId = result.FolderId, parentId = result.ParentId });
});

app.Run();