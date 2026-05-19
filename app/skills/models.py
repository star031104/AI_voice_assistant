from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class SkillWorkflowStep:
    id: str
    tool: str = ""
    args: Dict[str, Any] = field(default_factory=dict)
    when: str = "always"
    save_as: str = ""
    continue_on_error: bool = False
    required: bool = True
    description: str = ""
    # Graph / state-machine extensions
    action: str = "tool"          # tool | observe | replan | final | noop
    next: str = ""                # unconditional next step id
    on_success: str = ""          # jump when tool succeeds
    on_failure: str = ""          # jump when tool fails
    retry: int = 0                 # retry this step on failure
    loop_until: str = ""          # condition that stops loop
    max_loops: int = 1
    # Advanced workflow extensions
    parallel: List[Dict[str, Any]] = field(default_factory=list)  # [{tool,args,save_as}]
    subworkflow: str = ""       # call another workflow skill by name
    merge_as: str = ""          # where merged parallel/subworkflow output is saved
    pause_on_completion: bool = False
    branches: List[Dict[str, Any]] = field(default_factory=list)  # [{when,next}] conditional graph branches


@dataclass
class SkillWorkflow:
    enabled: bool = False
    auto_execute: bool = False
    priority: int = 0
    triggers: List[str] = field(default_factory=list)
    steps: List[SkillWorkflowStep] = field(default_factory=list)
    final: Dict[str, Any] = field(default_factory=dict)
    max_steps: int = 6
    start: str = ""
    graph: bool = False
    schema_version: str = "1.0"
    persist_state: bool = True
    resumable: bool = True
    allow_parallel: bool = True
    allow_subworkflow: bool = True


@dataclass
class SkillDefinition:
    name: str
    version: str = "1.0.0"
    description: str = ""
    path: str = ""                 # SKILL.md path
    root: str = ""                 # skill package directory
    skill_file: str = ""           # actual markdown file path
    workflow_file: str = ""        # external workflow.yaml path, if any
    metadata: Dict[str, Any] = field(default_factory=dict)
    body: str = ""
    raw_text: str = ""
    workflow: SkillWorkflow = field(default_factory=SkillWorkflow)
    source: str = "builtin"        # builtin | local | downloaded
    trust: str = "local"           # builtin | local | downloaded | untrusted
    enabled: bool = True
    has_scripts: bool = False
    has_references: bool = False
    has_assets: bool = False
    required_tools: List[str] = field(default_factory=list)
    required_bins: List[str] = field(default_factory=list)
    validation_warnings: List[str] = field(default_factory=list)
    execution_mode: str = "prompt"  # prompt | workflow | hybrid | legacy_frontmatter_workflow


@dataclass
class SkillSelection:
    skill: SkillDefinition
    score: int
    reason: str = ""


@dataclass
class SkillWorkflowResult:
    skill_name: str
    ok: bool
    completed: bool
    tool_results: List[Dict[str, Any]] = field(default_factory=list)
    observations: List[str] = field(default_factory=list)
    state: Dict[str, Any] = field(default_factory=dict)
    final_instruction: str = ""
    error: str = ""
    pending_confirmation: Dict[str, Any] | None = None
    execution_path: List[str] = field(default_factory=list)
    replanned: bool = False
    workflow_run_id: str = ""
    status: str = "finished"

    def to_prompt(self) -> str:
        import json
        return json.dumps({
            "skill": self.skill_name,
            "ok": self.ok,
            "completed": self.completed,
            "state": self.state,
            "observations": self.observations,
            "final_instruction": self.final_instruction,
            "error": self.error,
            "tool_results": self.tool_results,
            "execution_path": self.execution_path,
            "replanned": self.replanned,
            "workflow_run_id": self.workflow_run_id,
            "status": self.status,
        }, ensure_ascii=False, indent=2)
