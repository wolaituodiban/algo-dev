import Lean.Elab.Command
import Lean.DeclarationRange
import Lean.Util.CollectAxioms

open Lean Elab Command

namespace ProofAudit

def origin (env : Environment) (decl : Name) : Option Name := do
  let index ← env.getModuleIdxFor? decl
  return env.header.moduleNames[index.toNat]!

def checkEntry (env : Environment) (modules : NameSet) (file statement proof : Name)
    (refuted : Bool) : CommandElabM Unit := do
  let some (.defnInfo claim) := env.find? statement
    | logError m!"missing proposition definition {statement}"; return
  let some source := origin env statement
    | logError m!"missing source of {statement}"; return
  unless source.getPrefix == file.getPrefix.getPrefix && modules.contains source do
    logError m!"{statement} must be defined in a shared module of {file.getPrefix.getPrefix}"
  unless claim.type == mkSort .zero && claim.levelParams.isEmpty do
    logError m!"{statement} must be a closed Prop"
  if claim.value.isConstOf ``True || claim.value.isConstOf ``False then
    logError m!"{statement} is a truth constant"
  let some (.thmInfo thm) := env.find? proof
    | logError m!"missing theorem {proof}"; return
  unless origin env proof == some file do
    logError m!"{proof} must be proved in {file}"
  let goal := if refuted then mkApp (mkConst ``Not) (mkConst statement) else mkConst statement
  unless thm.levelParams.isEmpty && thm.type == goal do
    logError m!"wrong theorem type for {proof}, expected {goal}"

def check (inventory : String) : CommandElabM Unit := do
  let env ← getEnv
  let mut modules : NameSet := {}
  let mut expected : NameSet := {}
  unless inventory.endsWith "\n" do throwError "truncated proof inventory"
  for line in inventory.splitOn "\n" |>.dropLast do
    match line.splitOn "\t" with
    | ["M", name] =>
      let mod := name.toName
      if modules.contains mod then throwError "duplicate module {mod}"
      unless (env.getModuleIdx? mod).isSome do throwError "missing module {mod}"
      modules := modules.insert mod
    | ["T", path, claim, theoremName, flag] =>
      let file := path.toName
      let statement := claim.toName
      let proof := theoremName.toName
      unless modules.contains file && (flag == "true" || flag == "false") do
        throwError "invalid proof entry {line}"
      if expected.contains statement || expected.contains proof then throwError "duplicate proof entry {line}"
      expected := (expected.insert statement).insert proof
      checkEntry env modules file statement proof (flag == "true")
    | _ => throwError "invalid proof inventory row {line}"
  for dep in env.header.imports do
    unless dep.module == `Init || dep.module.getRoot == `Lean || modules.contains dep.module do
      throwError "unexpected project module {dep.module}"
  for mod in env.header.moduleNames, data in env.header.moduleData do
    unless modules.contains mod do
      if mod.getRoot == `Solver || mod.getRoot == `Verifier then
        throwError "unexpected project module {mod}"
      continue
    for dep in data.imports do
      if (dep.module.getRoot == `Solver && mod.getRoot != `Solver) ||
         (dep.module.getRoot == `Verifier && mod.getRoot != `Solver && mod.getRoot != `Verifier) then
        logError m!"invalid dependency: {mod} imports {dep.module}"
    for decl in data.constNames do
      let numbered := expected.contains decl
      if !numbered && (← findDeclarationRanges? decl).isNone then
        continue
      if let .str _ label := decl then
        if !numbered && (label.startsWith "p6_" || label.startsWith "claim6_") then
          logError m!"unexpected numbered declaration {decl} in {mod}"
      for ax in ← Lean.collectAxioms decl do
        unless [``propext, ``Classical.choice, ``Quot.sound].contains ax do
          logError m!"{mod}: {decl} uses forbidden axiom {ax}"

end ProofAudit
