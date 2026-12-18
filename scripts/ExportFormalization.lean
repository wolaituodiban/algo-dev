import FormulaRenderer

open Lean Lean.Elab Lean.Elab.Command FormulaRenderer

namespace GenericExport

def inSemanticModule (env : Environment) (modules : List Name) (n : Name) : Bool := Id.run do
  let some idx := env.getModuleIdxFor? n | return false
  return modules.contains env.header.moduleNames[idx.toNat]!

/-- A constrained field's type already states the predicate. Show the underlying default
    when the constructor carries exactly one datum and all remaining fields are proofs. -/
private def fieldDefault (v : Expr) : MetaM Expr := do
  let env ← getEnv
  let some name := v.getAppFn.constName? | return v
  let some (.ctorInfo ctor) := env.find? name | return v
  unless Lean.isStructure env ctor.induct && ctor.numFields > 1 &&
      ctor.numParams + ctor.numFields == v.getAppNumArgs do return v
  let args := v.getAppArgs.extract ctor.numParams v.getAppNumArgs
  let data ← args.filterM fun arg => return !(← Meta.isProof arg)
  if let #[x] := data then return x
  return v

def renderStructure (isLocal : Name → Bool) (name : Name) : TermElabM (Array String × Array String) := do
  let env ← getEnv
  let .inductInfo info ← getConstInfo name | throwError "Expected a structure: {name}"
  let ctor ← getConstInfo info.ctors.head!
  Meta.forallTelescope ctor.type fun args _ => do
    let fields := args.extract info.numParams args.size
    if fields.isEmpty then throwError "Empty structure: {name}"
    let params := args.extract 0 info.numParams
    let names := (Lean.getStructureInfo env name).fieldNames
    let values := (names.zip fields).foldl (fun m (k,v) => m.insert k v) ({} : NameMap Expr)
    let rendered ← names.mapM fun key => do
      let decl ← (values.get! key).fvarId!.getDecl
      let mut val? := none
      if let some fn := getEffectiveDefaultFnForField? env name key then
        let levels := info.levelParams.map mkLevelParam
        let some (_, v) ← Meta.instantiateStructDefaultValueFn? fn (some levels) params (pure ∘ values.get?)
          | throwError "Cannot instantiate default value for {name}.{key}"
        val? := some (← fieldDefault v)
      renderTyped isLocal key decl.type val?
    return (rendered, names.map symbol)

def renderDeclaration (isLocal : Name → Bool) (name : Name) : TermElabM (Array String × Array String) := do
  if Lean.isStructure (← getEnv) name then return ← renderStructure isLocal name
  let info ← getConstInfo name
  let lines ← match info with
    | .inductInfo i => do
      let mut lines := #[← renderTyped isLocal name info.type]
      for ctor in i.ctors do
        lines := lines.push (← renderTyped isLocal ctor (← getConstInfo ctor).type)
      pure lines
    | .defnInfo d => do
      if let some eqs ← Meta.getEqnsFor? name then
        eqs.mapM fun equation => do
          let thm ← getConstInfo equation
          Meta.forallTelescope thm.type fun params body => renderEquation isLocal params body
      else
        pure #[← renderTyped isLocal name d.type (some d.value)]
    | .opaqueInfo d => pure #[← renderTyped isLocal name d.type (some d.value)]
    | .thmInfo _ => pure #[← renderTyped isLocal name info.type]
    | _ => throwError "Unsupported semantic declaration: {name}"
  return (lines, #[symbol name])

structure SemanticDeclaration where
  category : String
  name : Name
  line : Nat
  column : Nat

def semanticDeclarations (env : Environment) (semanticModules : List Name) : TermElabM (List SemanticDeclaration) := do
  let mut names := #[]
  for mod in semanticModules do
    let some idx := env.getModuleIdx? mod | throwError "Missing semantic module {mod}"
    names := names ++ env.header.moduleData[idx.toNat]!.constNames
  let mut declarations : Array SemanticDeclaration := #[]
  for name in names do
    if let some idx := env.getModuleIdxFor? name then
      let category := env.header.moduleNames[idx.toNat]!.toString
      let info ← getConstInfo name
      if info.type.hasSorry || (info.value? true).any Expr.hasSorry then
        throwError "Incomplete semantic declaration: {name}"
      if let .recInfo _ := info then continue
      if info.isCtor || env.isProjectionFn name || Lean.Meta.isMatcherCore env name then
        continue
      let userName := (privateToUserName? name).getD name
      let some ranges ← Lean.findDeclarationRangesCore? name
        | if env.contains name.getPrefix || (← Lean.isAutoDeclOrPrivate_Internal userName) then continue
          else throwError "No source range for {name}"
      -- A source declaration has its own name token after the declaration keyword.
      -- Notation, deriving and recursor helpers point at the whole command or their owner.
      if ranges.selectionRange.pos == ranges.range.pos then continue
      if let some owner ← Lean.findDeclarationRangesCore? name.getPrefix then
        if owner.selectionRange.pos == ranges.selectionRange.pos then continue
      declarations := declarations.push {
        category, name, line := ranges.range.pos.line, column := ranges.range.pos.column
      }
  return declarations.toList.mergeSort fun a b =>
    if a.category != b.category then
      a.category <= b.category
    else if a.line != b.line then
      a.line <= b.line
    else if a.column != b.column then
      a.column <= b.column
    else
      a.name.toString <= b.name.toString

def transitiveUsage (env : Environment) (isLocal : Name → Bool) (roots : NameSet) : NameSet := Id.run do
  let mut used : NameSet := {}
  let mut toProcess := roots
  while let some current := toProcess.min? do
    toProcess := toProcess.erase current
    if !used.contains current then
      used := used.insert current
      match env.constants.find? current with
      | some info =>
        for dependency in info.getUsedConstantsAsSet do
          if !used.contains dependency && isLocal dependency then
            toProcess := toProcess.insert dependency
      | none => pure ()
  return used

end GenericExport

open GenericExport in
elab "#export_formalization " sources:ident+ : command => do
  let modules := sources.toList.map (·.getId)
  let payload ← Elab.Command.runTermElabM fun _ => do
    let env ← getEnv
    let isLocal := inSemanticModule env modules
    let declarations ← semanticDeclarations env modules
    let optimal := declarations.filter fun declaration =>
      declaration.category == "Objective" && declaration.name.getString! == "Optimal"
    let used ← match optimal with
      | [root] => pure (transitiveUsage env isLocal (({} : NameSet).insert root.name))
      | _ => throwError "Expected exactly one Optimal declaration"
    let mut symbols : Array String := #[]
    let mut formulas : Array (Array String) := #[]
    let mut consumed : Array (Array String) := #[]
    for declaration in declarations do
      let isStructure := Lean.isStructure env declaration.name
      let (rendered, declared) ← renderDeclaration isLocal declaration.name
      symbols := symbols ++ declared
      if declared.size == rendered.size then
        formulas := formulas ++ (rendered.zip declared).map (fun (formula, symbol) =>
          #[declaration.category, symbol, formula])
      else if declared.size == 1 then
        formulas := formulas ++ rendered.map (#[declaration.category, declared[0]!, ·])
      else
        throwError "Cannot associate formulas with declaration: {declaration.name}"
      if isStructure then
        let fields := (Lean.getStructureInfo env declaration.name).fieldNames
        for (symbol, field) in declared.zip fields do
          if (Lean.getProjFnForField? env declaration.name field).any used.contains then
            consumed := consumed.push #[declaration.category, symbol]
      else if used.contains declaration.name then
        consumed := consumed.push #[declaration.category, declared[0]!]
    if symbols.toList.length != symbols.toList.eraseDups.length then
      throwError "Duplicate exported symbols"
    return Json.arr #[toJson symbols, toJson formulas, toJson consumed]
  liftIO <| IO.println ("LEAN_EXPORT\t" ++ payload.compress)
