import Lean

open Lean Meta

namespace FormulaRenderer

/-- The document key stays independent of the typesetting of the symbol. -/
def symbol (name : Name) : String :=
  match ((privateToUserName? name).getD name).eraseMacroScopes with
  | .str _ s => s
  | other => other.toString

private def escape (s : String) : String :=
  String.join <| s.toList.map fun c => match c with
  | '\\' => "\\backslash{}"
  | '^' => "\\hat{}"
  | '~' => "\\sim{}"
  | '_' | '#' | '$' | '%' | '&' | '{' | '}' => "\\" ++ String.singleton c
  | _ => String.singleton c

def identifier (name : Name) : String :=
  let s := symbol name
  if s.length = 1 then escape s
  else if s.startsWith "C" && (s.drop 1).toString.toList.all Char.isDigit then
    "C_{" ++ (s.drop 1).toString ++ "}"
  else "\\mathrm{" ++ escape s ++ "}"

/-- Higher binding powers associate more tightly. Only break at complete logical operators. -/
private structure Formula where
  text : String
  prec : Nat := 100
  deriving Inhabited

private def atom (s : String) : Formula := { text := s }

private def Formula.atPrec (f : Formula) (p : Nat) : String :=
  if f.prec < p then "(" ++ f.text ++ ")" else f.text

private def Formula.inline (f : Formula) : String := f.text.replace "\n" " "

private inductive Assoc where
  | left | right | neither
  deriving BEq

private def binary (op : String) (p : Nat) (x y : Formula) (assoc := Assoc.neither) : Formula :=
  let lhs := x.atPrec (if assoc == .left then p else p + 1)
  let rhs := y.atPrec (if assoc == .right then p else p + 1)
  let sep := if p ≤ 30 then "\n" else " "
  ⟨lhs ++ sep ++ op ++ " " ++ rhs, p⟩

private def call (fn : Formula) (args : Array Formula) : Formula :=
  if args.isEmpty then fn else
    atom (fn.atPrec 90 ++ "(" ++ ", ".intercalate (args.toList.map Formula.inline) ++ ")")

private def gather (text : String) : String := Id.run do
  let mut lines := #[]
  let mut line := ""
  for part in text.splitOn "\n" do
    if !line.isEmpty && line.utf8ByteSize + part.utf8ByteSize >= 96 then
      lines := lines.push line
      line := ""
    line := if line.isEmpty then part else line ++ " " ++ part
  if lines.isEmpty then return line
  let body := " \\\\\n\\quad ".intercalate (lines.push line).toList
  return "\\begin{gathered}\n" ++ body ++ "\n\\end{gathered}"

private def branch (f : Formula) : String :=
  if f.text.utf8ByteSize < 200 then f.inline else (gather f.text).replace "\n" " "

private def casesFormula (cond yes no : Formula) : Formula :=
  atom ("\\begin{cases}" ++ branch yes ++ " & " ++ branch cond ++ " \\\\ " ++
    branch no ++ " & \\text{otherwise}\\end{cases}")

private def primitive? : Name → Option String
  | `Nat => some "\\mathbb{N}"
  | `Int => some "\\mathbb{Z}"
  | `Rat => some "\\mathbb{Q}"
  | `Real => some "\\mathbb{R}"
  | `ENNReal => some "\\mathbb{R}_{\\ge 0}^{\\infty}"
  | `True => some "\\top"
  | `False => some "\\bot"
  | `Bool.true => some "\\mathrm{true}"
  | `Bool.false => some "\\mathrm{false}"
  | `List.nil => some "[]"
  | `Option.none => some "\\mathrm{none}"
  | _ => none

private def namedFunction (n : Name) : Bool :=
  [`List, `List.Nodup, `List.head?, `List.getLast?, `List.get?, `List.reverse, `List.take, `List.drop,
   `List.map, `List.range, `Option, `Option.some, `Fin, `Finset, `Set, `Vector, `Bool, `String, `WithTop,
   `Prod.fst, `Prod.snd, `List.getD, `Option.getD, `Option.isSome, `BEq.beq,
   `Nat.min, `Nat.max, `Min.min, `Max.max, `Int.toNat].contains n

def semanticModules : List Name := [`Given, `Decision, `Derived, `Constraints, `Objective]

def inSemanticModule (env : Environment) (n : Name) : Bool := Id.run do
  let some idx := env.getModuleIdxFor? n | return false
  return semanticModules.contains env.header.moduleNames[idx.toNat]!

private def isLocalSymbol (n : Name) : MetaM Bool := do
  return inSemanticModule (← getEnv) n && !(← isMatcher n) && !n.isInternal

private def visibleArgs (fn : Expr) (args : Array Expr) : MetaM (Array Expr) := do
  let info ← getFunInfoNArgs fn args.size
  let mut result := #[]
  for arg in args, index in [:args.size] do
    if info.paramInfo[index]?.all (·.binderInfo.isExplicit) then
      result := result.push arg
  return result

private def fresh (n : Name) : MetaM Name := do
  let hint := if n.isAnonymous || n.isInaccessibleUserName then `x else n.eraseMacroScopes
  return (← getLCtx).getUnusedName hint

private def field (name : Name) (owner : Formula) : Formula :=
  atom (identifier name ++ "_{" ++ owner.inline ++ "}")

private def unsupported (e : Expr) : MetaM α :=
  throwError "Unsupported formula expression: {e}"

mutual
  private partial def term (expr : Expr) : MetaM Formula := do
    let e := expr.consumeMData
    match e with
    | .fvar id => return atom (identifier (← id.getDecl).userName)
    | .sort .zero => return atom "\\mathbf{Prop}"
    | .sort (.succ .zero) => return atom "\\mathbf{Type}"
    | .lit (.natVal n) => return atom (toString n)
    | .lit (.strVal s) => return atom ("\\texttt{" ++ escape (reprStr s) ++ "}")
    | .forallE n d b _ =>
      if !b.hasLooseBVar 0 && (!(← isProp e) || (← isProp d)) then
        let op := if ← isProp e then "\\implies" else "\\to"
        return binary op 15 (← term d) (← term (b.lowerLooseBVars 1 1)) .right
      return ← binder "\\forall" n d b
    | .lam n d b _ => binder "\\lambda" n d b
    | .letE n d v b _ =>
      let key ← fresh n
      let value ← term v
      withLocalDeclD key d fun x => do
        let rest ← term (b.instantiate1 x)
        let start := "\\mathrm{let}\\ " ++ identifier key ++ " = " ++ value.text
        return ⟨start ++ "\\ \\mathrm{in}\\ " ++ rest.text, 5⟩
    | .proj type i owner =>
      let some name := (getStructureInfo (← getEnv) type).fieldNames[i]? | unsupported e
      let base ← term owner
      return if type == `Subtype && i == 0 then base else field name base
    | .const .. | .app .. => application e
    | _ => unsupported e

  private partial def binder (op : String) (n : Name) (d b : Expr) : MetaM Formula := do
    let key ← fresh n
    let domain ← term d
    withLocalDeclD key d fun x => do
      let body ← term (b.instantiate1 x)
      return ⟨op ++ " " ++ identifier key ++ " : " ++ domain.inline ++ ",\\ " ++ body.text, 5⟩

  private partial def application (e : Expr) : MetaM Formula := do
    let fn := e.getAppFn.consumeMData
    let args := e.getAppArgs
    let .const name _ := fn | return call (← term fn) (← args.mapM term)
    if let some s := primitive? name then return atom s
    if name == `OfNat.ofNat then
      let some k := args[1]?.bind Expr.rawNatLit? | unsupported e
      let ty := args[0]!
      if [`Nat, `Int, `Rat, `Real, `ENNReal].any ty.isConstOf then return atom (toString k)
      if ty.isAppOf `Fin then
        return atom ("(" ++ toString k ++ " : " ++ (← term ty).inline ++ ")")
      return ← unsupported e
    if name == `Subtype.val && args.size ≥ 3 then
      let f ← term args[2]!
      return call f (← (args.extract 3 args.size).mapM term)
    if name == `Fin.val && args.size == 2 then return ← term args[1]!
    if name == `Subtype || name == `Exists || name == `Set.setOf then
      let some (.lam n d b _) := args.back?.map Expr.consumeMData | unsupported e
      if name == `Exists then return ← binder "\\exists" n d b
      let key ← fresh n
      let domain ← term d
      return ← withLocalDeclD key d fun x => do
        let pred ← term (b.instantiate1 x)
        return atom ("\\{" ++ identifier key ++ " : " ++ domain.inline ++ " \\mid " ++ pred.text ++ "\\}")
    if name == `ite && args.size == 5 then
      return casesFormula (← term args[1]!) (← term args[3]!) (← term args[4]!)
    if let some proj ← getProjectionFnInfo? name then
      if (← isLocalSymbol name) && args.size > proj.numParams then
        let owner ← term args[proj.numParams]!
        let rest := args.extract (proj.numParams + 1) args.size
        return call (field name owner) (← rest.mapM term)
    -- Implicit arguments to user definitions can change the value of a call.
    if ← isLocalSymbol name then return call (atom (identifier name)) (← args.mapM term)
    let visible ← visibleArgs fn args
    if [`Finset.sum, `Finset.prod].contains name && visible.size == 2 then
      let domain ← term visible[0]!
      let f := visible[1]!
      let .forallE n d _ _ ← inferType f | unsupported e
      let key ← fresh (if f.isLambda then f.bindingName! else n)
      return ← withLocalDeclD key d fun x => do
        let body ← term (mkApp f x).headBeta
        let op := if name == `Finset.sum then "\\sum" else "\\prod"
        return ⟨op ++ "_{" ++ identifier key ++ " \\in " ++ domain.inline ++ "} " ++ body.atPrec 61, 60⟩
    if name == `List.cons && visible.size == 2 && visible[1]!.isAppOf `List.nil then
      return atom ("[" ++ (← term visible[0]!).inline ++ "]")
    if [`Nat.cast, `Int.cast, `Int.ofNat, `NatCast.natCast, `IntCast.intCast].contains name && visible.size == 1 then
      let val ← term args.back!
      return atom ("(" ++ val.inline ++ " : " ++ (← term (← inferType e)).inline ++ ")")
    let rendered ← visible.mapM term
    if let #[x] := rendered then
      match name with
      | `Not => return ⟨"\\neg " ++ x.atPrec 41, 36⟩
      | `Neg.neg => return ⟨"-" ++ x.atPrec 71, 70⟩
      | `List.length | `Finset.card => return atom ("\\lvert " ++ x.inline ++ " \\rvert")
      | _ => pure ()
    if let #[x, y] := rendered then
      match name with
      | `And => return binary "\\land" 30 x y .right
      | `Or => return binary "\\lor" 25 x y .right
      | `Iff => return binary "\\iff" 10 x y
      | `Eq =>
        if ← isProp visible[0]! then return binary "\\iff" 10 x y
        return binary "=" 40 x y
      | `Dvd.dvd => return binary "\\mid" 40 x y
      | `Ne => return binary "\\ne" 40 x y
      | `LE.le => return binary "\\leq" 40 x y
      | `LT.lt => return binary "<" 40 x y
      | `GE.ge => return binary "\\geq" 40 x y
      | `GT.gt => return binary ">" 40 x y
      -- Membership.mem receives the container before its element.
      | `Membership.mem => return binary "\\in" 40 y x
      | `Subset => return binary "\\subseteq" 40 x y
      | `List.cons => return binary "\\mathbin{::}" 45 x y .right
      | `HAdd.hAdd => return binary "+" 50 x y .left
      | `HSub.hSub =>
        let op := if (← inferType e).isConstOf `Nat then "\\mathbin{\\dot{-}}" else "-"
        return binary op 50 x y .left
      | `HMul.hMul => return binary "\\cdot" 60 x y .left
      | `HDiv.hDiv =>
        let ty ← inferType e
        if ty.isConstOf `Int then return call (atom "\\operatorname{Int.ediv}") rendered
        let frac := "\\frac{" ++ x.inline ++ "}{" ++ y.inline ++ "}"
        if ty.isConstOf `Nat then
          let floor := atom ("\\left\\lfloor " ++ frac ++ " \\right\\rfloor")
          if let some (Nat.succ _) := y.text.toNat? then return floor
          return casesFormula (binary "=" 40 y (atom "0")) (atom "0") floor
        return atom frac
      | `HMod.hMod => return binary "\\bmod" 60 x y .left
      | `HPow.hPow => return ⟨x.atPrec 81 ++ "^{" ++ y.inline ++ "}", 80⟩
      | `Prod => return binary "\\times" 55 x y .right
      | `Prod.mk => return atom ("(" ++ x.inline ++ ", " ++ y.inline ++ ")")
      | `Union.union => return binary "\\cup" 50 x y .left
      | `Inter.inter => return binary "\\cap" 55 x y .left
      | _ => pure ()
    if namedFunction name then return call (atom (identifier name)) rendered
    throwError "Unsupported formula constant {name} in {e}"
end

/-- Wrap the TeX source without adding display rows inside a cases cell or splitting escaped spaces. -/
private def layout (text : String) : String := Id.run do
  let mut lines := #[]
  for row in (gather text).splitOn "\n" do
    let mut line := ""
    for part in row.splitOn " " do
      if !line.isEmpty && !line.endsWith "\\" && line.utf8ByteSize + part.utf8ByteSize ≥ 232 then
        lines := lines.push line
        line := ""
      line := if line.isEmpty then part else line ++ " " ++ part
    lines := lines.push line
  return "\n".intercalate lines.toList

def renderField (name : Name) (type : Expr) : MetaM String := do
  return layout (identifier name ++ " : " ++ (← term type).text)

def renderEquation (params : Array Expr) (e : Expr) : MetaM String := do
  let some (_, lhs, rhs) := e.eq? | unsupported e
  let mut formula ← if ← isProp lhs then do
      let body ← term rhs
      let text := if body.prec == 10 then body.atPrec 11 else body.text
      pure (Formula.mk ((← term lhs).inline ++ " \\iff " ++ text) 10)
    else term e
  -- Overlapping patterns produce hypotheses excluding earlier cases.
  for param in params.reverse do
    unless lhs.containsFVar param.fvarId! do
      unless (← isProof param) && !e.containsFVar param.fvarId! do
        throwError "Unsupported equation parameter {param} in {e}"
      formula := binary "\\implies" 15 (← term (← inferType param)) formula .right
  return layout formula.text

end FormulaRenderer
