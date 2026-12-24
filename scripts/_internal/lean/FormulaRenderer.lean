import Lean

open Lean Meta PrettyPrinter

namespace FormulaRenderer

/-- Keys in the document are independent of the notation chosen by Lean. -/
def symbol (name : Name) : String :=
  match ((privateToUserName? name).getD name).eraseMacroScopes with
  | .str _ s => s
  | other => other.toString

private def escape (s : String) (textMode := false) : String :=
  String.join <| s.toList.map fun c => match c with
  | '\'' => if textMode then "'" else "{}^{\\prime}"
  | '•' => if textMode then "•" else "\\bullet{}"
  | '‖' => if textMode then "‖" else "\\Vert{}"
  | '\\' => if textMode then "\\textbackslash{}" else "\\backslash{}"
  | '^' => "\\text{\\textasciicircum{}}"
  | '~' => "\\text{\\textasciitilde{}}"
  | '_' | '#' | '$' | '%' | '&' | '{' | '}' => "\\" ++ String.singleton c
  | _ => String.singleton c

/-- Keep each TeX group intact when wrapping long literals or escaped identifiers. -/
private def styled (command s : String) (textMode := false) : String := Id.run do
  let wrap := fun part => command ++ "{" ++ part ++ "}"
  let rendered := escape s textMode
  if rendered.utf8ByteSize ≤ 144 then return wrap rendered
  let mut groups := #[]
  let mut part := ""
  for c in s.toList do
    let piece := escape (String.singleton c) textMode
    if part.utf8ByteSize + piece.utf8ByteSize > 96 then
      groups := groups.push (wrap part)
      part := ""
    part := part ++ piece
  return "\n".intercalate (groups.push (wrap part)).toList

private def identifier (s : String) : String :=
  if s.length = 1 then escape s else styled "\\mathrm" s

/-- Preserve implicit data even if Lean could infer them from a later argument. -/
private partial def markCalls (env : Environment) (localDecl : Name → Bool) (e : Expr) (pos : SubExpr.Pos)
    (opts : Delaborator.OptionsPerPos) : Delaborator.OptionsPerPos := Id.run do
  let mut opts := opts
  match e with
  | .app .. =>
    let f := e.getAppFn.consumeMData
    if f.constName?.any localDecl then
      opts := opts.insert pos ((opts.getD pos {}).setBool `pp.explicit true)
    else
      opts := markCalls env localDecl f (pos.pushNaryFn e.getAppNumArgs) opts
    let projection := f.constName?.bind env.getProjectionFnInfo?
    for arg in e.getAppArgs, i in [:e.getAppNumArgs] do
      let atArg := pos.pushNaryArg e.getAppNumArgs i
      -- For a projection the receiver already fixes the parameters of its structure.
      if projection.any (fun p => !p.fromClass && i < p.numParams && p.numParams < e.getAppNumArgs) then
        opts := opts.insert atArg ((opts.getD atArg {}).setBool `pp.analysis.skip true)
      else
        opts := markCalls env localDecl arg atArg opts
  | .lam _ d b _ | .forallE _ d b _ =>
    opts := markCalls env localDecl d pos.pushBindingDomain opts
    opts := markCalls env localDecl b pos.pushBindingBody opts
  | .letE _ d v b _ =>
    opts := markCalls env localDecl d pos.pushLetVarType opts
    opts := markCalls env localDecl v pos.pushLetValue opts
    opts := markCalls env localDecl b pos.pushLetBody opts
  | .proj _ _ x => opts := markCalls env localDecl x pos.pushProj opts
  | .mdata _ x => opts := markCalls env localDecl x pos opts
  | _ => pure ()
  return opts

private def token (s : String) : String :=
  let t := s.trimAscii.toString
  if t.startsWith "\"" then styled "\\texttt" t true
  else if t.length > 1 && t.toList.all Char.isAlpha then identifier t
  else escape t

private def joinParts (parts : Array String) : String := Id.run do
  let mut r := ""
  for s in parts do
    if s.isEmpty then continue
    let tight := r.isEmpty || r.endsWith "(" || r.endsWith "[" || r.endsWith "\\{" ||
      s.startsWith ")" || s.startsWith "]" || s.startsWith "\\}" || s == "," || s == ";"
    let breakable := r.endsWith "," || r.endsWith ";" ||
      ((r.endsWith ")" || r.endsWith "\\}") && s.startsWith "(")
    let gap := if tight then "" else if breakable then "\n" else " "
    r := r ++ gap ++ s
  return r

/-- Work only with the parenthesized surface tree. New notations keep their own token order. -/
private partial def typeset (localDecl : Name → Bool) (stx : Syntax) : String := Id.run do
  let visit := typeset localDecl
  match stx with
  | .ident _ _ n _ =>
    let name := n.eraseMacroScopes
    return identifier (if localDecl name then symbol name else name.toString)
  | .atom _ s => return token s
  | .missing => return ""
  | .node _ k xs =>
    if k == `hygieneInfo then return ""
    -- An isolated symbolic atom is an operand. Encode it without a TeX name table.
    if let #[.atom _ s] := xs then
      if let [c] := s.trimAscii.toString.toList then
        if c.toNat > 127 && !isIdFirst c then
          return "{\\char" ++ toString c.toNat ++ "}"
    -- In a typed lambda binder the parser encodes a group of names as an application.
    if k == ``Parser.Term.basicFun && !xs.isEmpty then
      let binders := xs[0]!.getArgs.map fun b =>
        if b.isOfKind ``Parser.Term.typeAscription && b[1].isOfKind ``Parser.Term.app then
          b.setArg 1 (mkNullNode b[1].getArgs)
        else b
      return joinParts ((xs.set! 0 (mkNullNode binders)).map visit)
    if k == ``Parser.Term.app && xs.size == 2 then
      let f := xs[0]!
      let args := xs[1]!.getArgs.map fun arg =>
        if arg.isOfKind ``Parser.Term.paren && arg[1].isOfKind ``Parser.Term.app then
          visit arg[1]
        else visit arg
      let head := if f.isOfKind ``Parser.Term.explicit && localDecl f[1].getId then f[1] else f
      let sep := if args.foldl (fun size a => size + a.utf8ByteSize) (0 : Nat) > 96 then ",\n" else ", "
      return visit head ++ "(" ++ sep.intercalate args.toList ++ ")"
    if k == ``Parser.Term.proj && xs.size == 3 then
      let base := visit xs[0]!
      let field := visit xs[2]!
      if xs[2]!.isIdent then return field ++ "_{" ++ base.replace "\n" " " ++ "}"
      return base ++ "." ++ field
    let parts := xs.map visit
    if xs.size == 3 && xs[1]!.isAtom && xs[1]!.getAtomVal.trimAscii == "^" then
      return parts[0]! ++ "^{" ++ (parts[2]!.replace "\n" " ") ++ "}"
    if xs.size == 3 && xs[1]!.isAtom && !xs[0]!.isAtom && !xs[2]!.isAtom &&
        parts[0]!.utf8ByteSize + parts[2]!.utf8ByteSize > 64 then
      return parts[0]! ++ "\n" ++ parts[1]! ++ " " ++ parts[2]!
    return joinParts parts

private def layout (s : String) : String := Id.run do
  let mut lines := #[]
  let mut line := ""
  for part in s.splitOn "\n" do
    if !line.isEmpty && line.utf8ByteSize + part.utf8ByteSize ≥ 96 then
      lines := lines.push line
      line := ""
    line := if line.isEmpty then part else line ++ " " ++ part
  let rows := if lines.isEmpty then line else
    "\\begin{gathered}\n" ++ " \\\\\n\\quad ".intercalate (lines.push line).toList ++ "\n\\end{gathered}"
  let mut wrapped := #[]
  for row in rows.splitOn "\n" do
    line := ""
    for word in row.splitOn " " do
      if !line.isEmpty && line.utf8ByteSize + word.utf8ByteSize ≥ 232 then
        wrapped := wrapped.push line
        line := ""
      line := if line.isEmpty then word else line ++ " " ++ word
    wrapped := wrapped.push line
  return "\n".intercalate wrapped.toList

private def surface (isLocal : Name → Bool) (e : Expr) : MetaM String := do
  let env ← getEnv
  let lctx := (← getLCtx).sanitizeNames.run' { options := (← getOptions) }
  withLCtx' lctx <| withOptions (fun opts => opts
      |>.setBool `pp.funBinderTypes true
      |>.setBool `pp.privateNames true
      |>.setBool `pp.structureInstances.defaults true
      |>.setBool `pp.fieldNotation.generalized false
      |>.setBool `pp.analyze true
      |>.setBool `pp.analyze.trustOfNat false
      |>.setBool `pp.analyze.trustOfScientific false
      |>.setBool `pp.analyze.checkInstances true
      |>.setBool `pp.deepTerms true
      |>.setBool `pp.proofs.withType true
      |>.set `pp.maxSteps (1000000 : Nat)) do
    let e ← erasePatternRefAnnotations e
    let calls := fun n => isLocal n && !env.isProjectionFn n && !isMatcherCore env n
    let opts := markCalls env calls e .root (← Delaborator.topDownAnalyze e)
    let stx ← PrettyPrinter.delab e opts
    let stx := (sanitizeSyntax stx).run' { options := (← getOptions) }
    return typeset isLocal (← PrettyPrinter.parenthesizeTerm stx)

def renderTyped (isLocal : Name → Bool) (name : Name) (type : Expr) (value? : Option Expr := none) :
    MetaM String := do
  let mut text := identifier (symbol name) ++ " : " ++ (← surface isLocal type)
  if let some value := value? then text := text ++ "\n:= " ++ (← surface isLocal value)
  return layout text

def renderEquation (isLocal : Name → Bool) (params : Array Expr) (e : Expr) : MetaM String := do
  let some (_, lhs, rhs) := e.eq? | throwError "Expected definitional equation, got {e}"
  if lhs.isConst && params.isEmpty && !(← isProp lhs) then
    return ← renderTyped isLocal lhs.constName! (← inferType lhs) (some rhs)
  let body := if ← isProp lhs then mkIff lhs rhs else e
  return layout (← surface isLocal (← mkForallFVars params body))

end FormulaRenderer
