LEAN_EXPORT_SOURCE = r"""import Objective
import Mathlib.Data.Rat.Defs
import LeanTeX.Builtins
import Lean.Elab.Command

open Lean Lean.Elab Lean.Elab.Command LeanTeX

namespace GenericExport

def displayName (name : Name) : String :=
  (Lean.privateToUserName? name).getD name |>.getString!.toLatex

latex_pp_rules (kind := const)
  | Expr.const name _ => return LatexData.atomString (displayName name)

latex_pp_rules (kind := lit)
  | Expr.lit (Literal.strVal value) => return LatexData.atomString value

latex_pp_const_rule List.nil := return LatexData.atomString "[]"
latex_pp_app_rules (const := List.nil)
  | _, _ => return LatexData.atomString "[]"
latex_pp_const_rule Rat := return LatexData.atomString "\\mathbb{Q}"
latex_pp_const_rule True := return LatexData.atomString "\\top"
latex_pp_const_rule False := return LatexData.atomString "\\bot"

latex_pp_app_rules (const := List.cons)
  | _, #[_, head, tail] => do
      let first ← latexPP head
      let rest ← latexPP tail
      return first ++ LatexData.rightAssocOp " :: " 65 ++ rest

latex_pp_app_rules (const := Subtype)
  | _, #[domain, predicate] => do
      let base ← latexPP domain
      withBindingBodyUnusedName' predicate `x fun name body => do
        let condition ← latexPP body
        return LatexData.ofString (
          "\\{" ++ name.toLatex ++ " : " ++ base.latex.1 ++ " \\mid " ++ condition.latex.1 ++ "\\}")

latex_pp_app_rules (const := ite)
  | _, #[_, condition, _, ifTrue, ifFalse] => do
      let c ← latexPP condition
      let t ← latexPP ifTrue
      let f ← latexPP ifFalse
      return LatexData.ofString (
        "\\begin{cases} " ++ t.latex.1 ++ " & " ++ c.latex.1 ++ " \\\\ " ++
        f.latex.1 ++ " & \\text{otherwise} \\end{cases}")

latex_pp_app_rules (const := Or)
  | _, #[left, right] => do
      let a ← latexPP left
      let b ← latexPP right
      return a ++ LatexData.nonAssocOp " \\lor " 30 ++ b

latex_pp_app_rules (const := And)
  | _, #[left, right] => do
      let a ← latexPP left
      let b ← latexPP right
      return a ++ LatexData.nonAssocOp " \\land " 35 ++ b

latex_pp_rules (kind := proj)
  | Expr.proj typeName index struct => do
      let info := Lean.getStructureInfo (← getEnv) typeName
      let field := info.fieldNames[index]!
      let parent ← latexPP struct
      return parent ++ "." ++ field.toString.toLatex

def normalize (value : String) : String :=
  " ".intercalate (value.split Char.isWhitespace |>.filter (not ·.isEmpty))

def pp (e : Expr) : TermElabM String := do
  let result ← LeanTeX.run_latexPP e {}
  return normalize result

def fieldLatex (e : Expr) : TermElabM String := do
  let decl ← e.fvarId!.getDecl
  let type ← pp decl.type
  return decl.userName.toString.toLatex ++ " : " ++ type

def renderStructure (name : Name) : TermElabM (Array String × Array String) := do
  let info ← getConstInfo name
  match info with
  | .inductInfo structureInfo =>
      let constructor ← getConstInfo structureInfo.ctors.head!
      Meta.forallTelescope constructor.type fun args _ => do
        let fields := args.extract structureInfo.numParams args.size
        if fields.isEmpty then
          throwError "Empty structure: {name}"
        let renderedFields ← fields.mapM fieldLatex
        let symbols ← fields.mapM fun field => do
          let decl ← field.fvarId!.getDecl
          return decl.userName.toString.toLatex
        return (renderedFields, symbols)
  | _ => throwError "Expected a structure: {name}"

def renderDefinition (name : Name) : TermElabM (Array String × Array String) := do
  let some equations ← Meta.getEqnsFor? name
    | throwError "No definitional equations for {name}"
  let formulas ← equations.mapM fun equation => do
    let info ← getConstInfo equation
    Meta.forallTelescope info.type fun _ body => pp body
  return (formulas, #[displayName name])

def moduleCategory (env : Environment) (name : Name) : Option String := do
  let index ← env.getModuleIdxFor? name
  let moduleName := env.header.moduleNames[index.toNat]!
  if [`Given, `Decision, `Derived, `Constraints, `Objective].contains moduleName then
    some moduleName.toString
  else
    none

def generatedSuffixes : List String := [
  "mk", "rec", "recOn", "casesOn", "noConfusion", "noConfusionType", "ctorIdx", "toCtorIdx",
  "mk.inj", "mk.injEq", "mk.noConfusion", "mk.sizeOf_spec", "below", "brecOn",
  "below.rec", "below.cons", "below.single", "below.casesOn"
]

def generatedByStructure (env : Environment) (structures : List Name) (name : Name) : Bool :=
  structures.any fun root =>
    let info := Lean.getStructureInfo env root
    let fields := info.fieldNames.map fun field => Name.mkStr root field.toString
    fields.contains name ||
      (root.isPrefixOf name && generatedSuffixes.contains (name.replacePrefix root .anonymous).toString)

structure SemanticDeclaration where
  category : String
  name : Name
  line : Nat
  column : Nat

def semanticDeclarations (env : Environment) : TermElabM (List SemanticDeclaration) := do
  let structures := env.constants.toList.filterMap fun (candidate, _) =>
    if (moduleCategory env candidate).isSome && Lean.isStructureLike env candidate then
      some candidate
    else
      none
  let mut declarations : Array SemanticDeclaration := #[]
  for (name, info) in env.constants.toList do
    if let some category := moduleCategory env name then
      let isMatcher ← Lean.Meta.isMatcher name
      let isProjection ← Lean.isProjectionFn name
      let generated := generatedByStructure env structures name
      let internal := name.isInternal && !Lean.isPrivateName name
      let generatedProof := name.getString!.startsWith "proof_"
      unless isMatcher || isProjection || generated || internal || generatedProof do
        match info with
        | .inductInfo _ | .defnInfo _ =>
            let some ranges ← Lean.findDeclarationRanges? name
              | throwError "No source range for {name}"
            declarations := declarations.push {
              category, name, line := ranges.range.pos.line, column := ranges.range.pos.column
            }
        | .ctorInfo _ | .recInfo _ => pure ()
        | _ => throwError "Unsupported semantic declaration: {name}"
  return declarations.toList.mergeSort fun a b =>
    if a.category != b.category then
      a.category <= b.category
    else if a.line != b.line then
      a.line <= b.line
    else if a.column != b.column then
      a.column <= b.column
    else
      a.name.toString <= b.name.toString

def transitiveUsage (env : Environment) (roots : NameSet) : NameSet := Id.run do
  let mut used : NameSet := {}
  let mut toProcess := roots
  while !toProcess.isEmpty do
    let current := toProcess.min.get!
    toProcess := toProcess.erase current
    if !used.contains current then
      used := used.insert current
      match env.constants.find? current with
      | some info =>
        for dependency in info.getUsedConstantsAsSet do
          if !used.contains dependency then
            toProcess := toProcess.insert dependency
      | none => pure ()
  return used

def formatFormula (formula : String) : String :=
  let withCases := formula.replace " \\\\ " " \\\\ \n"
  let withLogic := withCases.replace " \\land " " \\\\ \n\\land "
  let withForall := withLogic.replace " \\forall " " \\\\ \n\\forall "
  let withImplication := withForall.replace " \\implies " " \\\\ \n\\implies "
  let withUnions := withImplication.replace "iUnion" "\\bigcup"
  let broken := if formula.length <= 200 then withUnions else
    ((withUnions.replace " :: " " \\\\ \n:: ").replace "\\bigcup" " \\\\ \n\\bigcup").replace " \n" "\n"
  let cleaned := broken.splitOn "\n" |>.map String.trimRight
  if formula.length <= 200 || formula.startsWith "\\begin{cases}" then
    "\n".intercalate cleaned
  else
    "\\begin{gathered}\n" ++ "\n".intercalate cleaned ++ "\n\\end{gathered}"

def formulaLine (category symbol formula : String) : String :=
  let encoded := formatFormula formula |>.replace "\n" "⏎"
  s!"FORMULA\t{category}\t{symbol}\t{encoded}"

end GenericExport

open GenericExport in
elab "#export_formalization" : command => do
  let lines ← Elab.Command.runTermElabM fun _ => do
    let declarations ← semanticDeclarations (← getEnv)
    let optimal := declarations.filter fun declaration =>
      declaration.category == "Objective" && declaration.name.getString! == "Optimal"
    let used ← match optimal with
      | [root] => pure (transitiveUsage (← getEnv) (({} : NameSet).insert root.name))
      | _ => throwError "Expected exactly one Optimal declaration"
    let mut symbols : Array String := #[]
    let mut formulas : Array String := #[]
    let mut consumed : Array String := #[]
    for declaration in declarations do
      let isStructure := Lean.isStructureLike (← getEnv) declaration.name
      let (rendered, declared) ←
        if isStructure then
          renderStructure declaration.name
        else
          renderDefinition declaration.name
      symbols := symbols ++ declared
      if declared.size == rendered.size then
        formulas := formulas ++ (rendered.zip declared).map (fun (formula, symbol) =>
          formulaLine declaration.category symbol formula)
      else if declared.size == 1 then
        formulas := formulas ++ rendered.map (formulaLine declaration.category declared[0]!)
      else
        throwError "Cannot associate formulas with declaration: {declaration.name}"
      if isStructure then
        let fields := (Lean.getStructureInfo (← getEnv) declaration.name).fieldNames
        for (symbol, field) in declared.zip fields do
          if used.contains (Name.mkStr declaration.name field.toString) then
            consumed := consumed.push s!"CONSUMED\t{declaration.category}\t{symbol}"
      else if used.contains declaration.name then
        consumed := consumed.push s!"CONSUMED\t{declaration.category}\t{declared[0]!}"
    if symbols.toList.length != symbols.toList.eraseDups.length then
      throwError "Duplicate exported symbols"
    return #["SYMBOLS\t" ++ "\t".intercalate symbols.toList] ++ formulas ++ consumed
  for line in lines do
    liftIO <| IO.println line

#export_formalization
"""
