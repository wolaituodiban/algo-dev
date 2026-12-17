import Lean.Elab.Command
import Lean.DeclarationRange
import Lean.Util.CollectAxioms

open Lean Elab Command

namespace ProofAudit

def origin (env : Environment) (decl : Name) : Option Name := do
  let index ← env.getModuleIdxFor? decl
  return env.header.moduleNames[index.toNat]!

def check (modules : List Name) (entries : List (Name × Name × Name × Bool)) : CommandElabM Unit := do
  let env ← getEnv
  let mut expected : NameSet := {}
  for (file, statement, proof, refuted) in entries do
    expected := (expected.insert statement).insert proof
    let some (.defnInfo claim) := env.find? statement
      | logError m!"missing proposition definition {statement}"; continue
    let some source := origin env statement
      | logError m!"missing source of {statement}"; continue
    unless source.getPrefix == file.getPrefix.getPrefix && modules.contains source do
      logError m!"{statement} must be defined in a shared module of {file.getPrefix.getPrefix}"
    unless claim.type == mkSort .zero && claim.levelParams.isEmpty do
      logError m!"{statement} must be a closed Prop"
    if claim.value.isConstOf ``True || claim.value.isConstOf ``False then
      logError m!"{statement} is a truth constant"
    let some (.thmInfo thm) := env.find? proof
      | logError m!"missing theorem {proof}"; continue
    unless origin env proof == some file do
      logError m!"{proof} must be proved in {file}"
    let goal := if refuted then mkApp (mkConst ``Not) (mkConst statement) else mkConst statement
    unless thm.levelParams.isEmpty && thm.type == goal do
      logError m!"wrong theorem type for {proof}, expected {goal}"
  -- Start from the named proofs and source declarations, not compiler-generated IR.
  -- CollectAxioms follows all logical dependencies, including generated and private proofs.
  let mut visited : CollectAxioms.State := {}
  for mod in modules do
    let some idx := env.getModuleIdx? mod
      | throwError "missing module {mod}"
    let data := env.header.moduleData[idx.toNat]!
    for dep in data.imports do
      if (dep.module.getRoot == `Solver && mod.getRoot != `Solver) ||
         (dep.module.getRoot == `Verifier && mod.getRoot != `Solver && mod.getRoot != `Verifier) then
        logError m!"invalid dependency: {mod} imports {dep.module}"
    for decl in data.constNames do
      if !expected.contains decl && (← findDeclarationRanges? decl).isNone then
        continue
      if let .str _ label := decl then
        if (label.startsWith "p6_" || label.startsWith "claim6_") && !expected.contains decl then
          logError m!"unexpected numbered declaration {decl} in {mod}"
      let (_, state) := ((CollectAxioms.collect decl).run env).run visited
      for ax in state.axioms do
        unless [``propext, ``Classical.choice, ``Quot.sound].contains ax do
          logError m!"{mod}: {decl} uses forbidden axiom {ax}"
      visited := { state with axioms := #[] }

end ProofAudit
