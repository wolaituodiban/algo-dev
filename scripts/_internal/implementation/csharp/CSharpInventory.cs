using System;
using System.Linq;
using System.Text;
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

// §8 方案实现映射。只解析标准输入中的源码，不加载目标程序集。
Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
var tree = CSharpSyntaxTree.ParseText(Console.In.ReadToEnd());
var error = tree.GetDiagnostics().FirstOrDefault(d => d.Severity == DiagnosticSeverity.Error);
if (error != null)
{
    Console.Error.WriteLine(error);
    return 1;
}
var methods = tree.GetRoot().DescendantNodes().OfType<MethodDeclarationSyntax>()
    .Where(m => m.Body != null || m.ExpressionBody != null);
Console.Write(JsonSerializer.Serialize(methods.Select(Describe)));
return 0;

static string Qualified(NameSyntax name) => string.Join(".", name.DescendantTokens()
    .Where(t => t.IsKind(SyntaxKind.IdentifierToken)).Select(t => t.ValueText));

static string AttributeName(AttributeSyntax attribute)
{
    const string suffix = "Attribute";
    var name = attribute.Name;
    var first = name.GetFirstToken();
    var text = Qualified(name);
    if (first.IsKind(SyntaxKind.IdentifierToken))
    {
        var aliases = attribute.Ancestors().SelectMany(n => n switch
        {
            CompilationUnitSyntax unit => unit.Usings,
            BaseNamespaceDeclarationSyntax ns => ns.Usings,
            _ => default
        });
        var alias = aliases.FirstOrDefault(u => u.Alias?.Name.Identifier.ValueText == first.ValueText);
        if (alias == null && name is IdentifierNameSyntax)
            alias = aliases.FirstOrDefault(u => u.Alias?.Name.Identifier.ValueText == text + suffix);
        if (alias?.Name is NameSyntax target)
            text = Qualified(target) + text[first.ValueText.Length..];
    }
    return text.EndsWith(suffix, StringComparison.Ordinal) ? text[..^suffix.Length] : text;
}

static string[] Attributes(SyntaxList<AttributeListSyntax> lists, string target) => lists
    .Where(list => list.Target == null || list.Target.Identifier.ValueText == target)
    .SelectMany(list => list.Attributes).Select(AttributeName).ToArray();

static object Describe(MethodDeclarationSyntax method)
{
    var scopes = method.Ancestors().Reverse().Select(n => n switch
    {
        BaseNamespaceDeclarationSyntax ns => Qualified(ns.Name),
        TypeDeclarationSyntax type => type.Identifier.ValueText,
        _ => null
    }).Where(name => name != null);
    var parameters = method.ParameterList.Parameters.Select(p => new
    {
        name = p.Identifier.ValueText,
        type = p.Type?.ToString(),
        input = !p.Modifiers.Any(SyntaxKind.OutKeyword),
        output = p.Modifiers.Any(SyntaxKind.OutKeyword) ||
            p.Modifiers.Any(SyntaxKind.RefKeyword) && !p.Modifiers.Any(SyntaxKind.ReadOnlyKeyword),
        modifier = p.Modifiers.ToString(),
        value = p.Default?.Value.WithoutTrivia().ToString()
    });
    var outputs = method.ReturnType switch
    {
        PredefinedTypeSyntax t when t.Keyword.IsKind(SyntaxKind.VoidKeyword) => Array.Empty<string>(),
        TupleTypeSyntax tuple => tuple.Elements.Select((e, i) =>
            "return." + (e.Identifier.IsKind(SyntaxKind.None) ? $"Item{i + 1}" : e.Identifier.ValueText)).ToArray(),
        _ => new[] { "return" }
    };
    var position = method.Identifier.GetLocation().GetLineSpan().StartLinePosition;
    var owner = method.Parent as TypeDeclarationSyntax;
    return new
    {
        name = string.Join(".", scopes.Append(method.Identifier.ValueText)),
        attributes = Attributes(method.AttributeLists, "method"),
        typeAttributes = Attributes(owner?.AttributeLists ?? default, "type"),
        isPublic = method.Modifiers.Any(SyntaxKind.PublicKeyword),
        isInternal = method.Modifiers.Any(SyntaxKind.InternalKeyword)
            && !method.Modifiers.Any(SyntaxKind.ProtectedKeyword),
        isStatic = method.Modifiers.Any(SyntaxKind.StaticKeyword),
        returnType = method.ReturnType.ToString(),
        line = position.Line + 1,
        column = position.Character + 1,
        parameters,
        outputs
    };
}
