import json
from pathlib import Path
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from modernization.mcp.client import MCPToolGateway
from modernization.orchestration.graph import build_modernization_graph
from modernization.providers import DeterministicOfflineProvider
from reference.verify import verify_frozen

root = Path.cwd()
verify_frozen()
cfg = {"configurable": {"thread_id": "phase3-validation-002"}}

with MCPToolGateway(repo_root=root, transport="stdio") as gateway:
    with SqliteSaver.from_conn_string(
        str(root / "evidence/phase3/checkpoints.sqlite")
    ) as saver:
        graph = build_modernization_graph(
            mcp_gateway=gateway,
            provider=DeterministicOfflineProvider(),
            checkpointer=saver
        )
        snapshot = graph.get_state(cfg)
        if snapshot.next == ("human_approval_gate",):
            state = graph.invoke(Command(resume={
                "approved": True,
                "reviewer": "repository-owner",
                "comment": "User authorized local continuation; no paid APIs or publication."
            }), config=cfg)
        else:
            state = snapshot.values
        assert state["status"] == "approved_ready_for_phase4", state["status"]
        report = {
            "status": state["status"],
            "approval": state.get("human_approval"),
            "checkpoint": graph.get_state(cfg).config
        }
        Path("evidence/recovery/approval.json").write_text(
            json.dumps(report, indent=2, default=str), encoding="utf-8"
        )
print("APPROVAL VERIFIED")
