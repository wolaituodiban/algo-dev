import Objective
import FormulaRenderer

open Lean Lean.Elab Lean.Elab.Command FormulaRenderer

namespace GenericExport

def fieldLatex (e : Expr) : TermElabM String := do
  let decl ← e.fvarId!.getDecl
  renderField decl.userName decl.type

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
          return symbol decl.userName
        return (renderedFields, symbols)
  | _ => throwError "Expected a structure: {name}"

def renderDefinition (name : Name) : TermElabM (Array String × Array String) := do
  let some equations ← Meta.getEqnsFor? name
    | throwError "No definitional equations for {name}"
  let formulas ← equations.mapM fun equation => do
    let info ← getConstInfo equation
    Meta.forallTelescope info.type fun params body => renderEquation params body
  return (formulas, #[symbol name])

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
  let mut names := #[]
  for mod in semanticModules do
    let some idx := env.getModuleIdx? mod | throwError "Missing semantic module {mod}"
    names := names ++ env.header.moduleData[idx.toNat]!.constNames
  let structures := names.toList.filter (Lean.isStructure env)
  let mut declarations : Array SemanticDeclaration := #[]
  for name in names do
    if let some idx := env.getModuleIdxFor? name then
      let category := env.header.moduleNames[idx.toNat]!.toString
      let info ← getConstInfo name
      let isMatcher ← Lean.Meta.isMatcher name
      let isProjection ← Lean.isProjectionFn name
      let generated := generatedByStructure env structures name
      let internal := name.isInternal && !Lean.isPrivateName name
      let generatedProof := (symbol name).startsWith "proof_"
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
  while let some current := toProcess.min? do
    toProcess := toProcess.erase current
    if !used.contains current then
      used := used.insert current
      match env.constants.find? current with
      | some info =>
        for dependency in info.getUsedConstantsAsSet do
          if !used.contains dependency && inSemanticModule env dependency then
            toProcess := toProcess.insert dependency
      | none => pure ()
  return used

def formulaLine (category symbol formula : String) : String :=
  let encoded := formula |>.replace "\n" "⏎"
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
      let isStructure := Lean.isStructure (← getEnv) declaration.name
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
