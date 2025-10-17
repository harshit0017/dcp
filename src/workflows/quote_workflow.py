"""Interactive Temporal workflow orchestrating the CPQ conversation."""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Dict, List, Optional

from temporalio import workflow


def _empty_state() -> Dict[str, Any]:
    return {
        "customer_name": "Customer",
        "company_name": "Company",
        "requirements": {
            "gpm": None,
            "head_ft": None,
            "fluid": None,
            "power": None,
            "environment": None,
            "maintenance_preference": None,
        },
        "configuration": None,
        "bom": [],
        "pricing": None,
        "canvas": None,
        "canvas_path": None,
        "conversation_history": [],
        "quote_requested": False,
    }


@workflow.defn
class QuoteWorkflow:
    """Conversation-driven CPQ workflow with Temporal state tracking."""

    def __init__(self) -> None:
        self._state_dict = _empty_state()
        self._pending_user_messages: List[str] = []
        self._latest_response: Optional[str] = None
        self._completed: bool = False
        self._canvas_path: Optional[str] = None
        self._quote_generated: bool = False

    async def _execute_turn(self, user_message: Optional[str], max_turns: int = 3) -> None:
        """Execute one agent turn and update workflow state."""
        result = await workflow.execute_activity(
            "run_agent_turn",
            {
                "state": self._state_dict,
                "user_message": user_message,
                "max_turns": max_turns,
            },
            start_to_close_timeout=timedelta(minutes=2),
        )

        # Merge the entire state from the agent turn
        # This ensures conversation_history, requirements, and all other fields are synced
        self._state_dict = result["state"]
        self._latest_response = result["response"]

        if result.get("canvas_path"):
            self._canvas_path = result["canvas_path"]
            self._state_dict["canvas_path"] = result["canvas_path"]

        if result.get("done") and self._canvas_path:
            self._completed = True

    async def _run_pipeline_if_ready_DEPRECATED(self) -> None:
        """DEPRECATED: Pipeline now runs inside the agent's request_quote tool."""
        """Run the quote generation pipeline if requirements are ready."""
        if self._quote_generated or not self._state_dict.get("quote_requested"):
            return

        workflow.logger.info("Pipeline triggered - requirements are ready")
        requirements = self._state_dict["requirements"]

        # Step 1: Select pump configuration
        selection = await workflow.execute_activity(
            "select_configuration",
            {"requirements": requirements},
            start_to_close_timeout=timedelta(minutes=2),
        )

        if selection.get("status") != "ok":
            # No exact match found - inform agent and reset quote_requested
            workflow.logger.info(f"No exact match found: {selection.get('status')}")
            self._state_dict["quote_requested"] = False
            payload: Dict[str, Any] = {"status": selection.get("status")}
            if selection.get("nearest"):
                payload["nearest"] = selection["nearest"]

            agent_result = await workflow.execute_activity(
                "run_agent_turn",
                {
                    "state": self._state_dict,
                    "user_message": "__PIPELINE_RESULT__ " + json.dumps(payload),
                    "max_turns": 2,  # Allow agent to process pipeline result without user input
                },
                start_to_close_timeout=timedelta(minutes=2),
            )
            # Update state with agent's response
            self._state_dict = agent_result["state"]
            self._latest_response = agent_result["response"]
            return

        configuration = selection["configuration"]
        rationale = selection["rationale"]
        workflow.logger.info(f"Configuration selected: {configuration.get('family')}")

        # Step 2: Validate configuration
        validation = await workflow.execute_activity(
            "validate_configuration_activity",
            {"configuration": configuration},
            start_to_close_timeout=timedelta(minutes=1),
        )

        if not validation.get("ok"):
            # Validation failed - inform agent and reset quote_requested
            workflow.logger.info(f"Validation failed: {validation.get('violations')}")
            self._state_dict["quote_requested"] = False
            invalid_payload = {
                "status": "invalid",
                "violations": validation.get("violations", []),
                "configuration": configuration,
                "rationale": rationale,
            }
            agent_result = await workflow.execute_activity(
                "run_agent_turn",
                {
                    "state": self._state_dict,
                    "user_message": "__PIPELINE_RESULT__ " + json.dumps(invalid_payload),
                    "max_turns": 2,  # Allow agent to process validation failure
                },
                start_to_close_timeout=timedelta(minutes=2),
            )
            # Update state with agent's response
            self._state_dict = agent_result["state"]
            self._latest_response = agent_result["response"]
            # Do not mark completed; continue conversation loop
            return

        # Step 3: Expand BOM
        workflow.logger.info("Expanding BOM for configuration")
        bom_result = await workflow.execute_activity(
            "expand_bom_activity",
            {"configuration": configuration},
            start_to_close_timeout=timedelta(minutes=2),
        )

        # Step 4: Calculate pricing
        existing_pricing = self._state_dict.get("pricing")
        discount_pct = None
        if isinstance(existing_pricing, dict):
            discount_pct = existing_pricing.get("discount_pct")

        workflow.logger.info(f"Calculating pricing with discount: {discount_pct}")
        pricing = await workflow.execute_activity(
            "calculate_pricing_activity",
            {
                "list_total": bom_result["total"],
                "discount_pct": discount_pct,
            },
            start_to_close_timeout=timedelta(minutes=1),
        )

        # Step 5: Persist canvas to file
        workflow.logger.info("Persisting canvas to file")
        canvas_path = await workflow.execute_activity(
            "persist_canvas_activity",
            {
                "customer_name": self._state_dict["customer_name"],
                "company_name": self._state_dict["company_name"],
                "requirements": requirements,
                "configuration": configuration,
                "bom": bom_result["bom"],
                "pricing": pricing,
                "rationale": rationale,
            },
            start_to_close_timeout=timedelta(minutes=1),
        )

        # Update workflow state with all pipeline results
        self._state_dict["configuration"] = configuration
        self._state_dict["bom"] = bom_result["bom"]
        self._state_dict["pricing"] = pricing
        self._state_dict["canvas_path"] = canvas_path
        self._canvas_path = canvas_path
        self._quote_generated = True

        workflow.logger.info(f"Quote generated successfully: {canvas_path}")

        # Step 6: Inform agent of successful completion
        summary_payload = {
            "status": "success",
            "configuration": configuration,
            "pricing": pricing,
            "bom_total": bom_result["total"],
            "canvas_path": canvas_path,
            "rationale": rationale,
        }

        agent_result = await workflow.execute_activity(
            "run_agent_turn",
            {
                "state": self._state_dict,
                "user_message": "__PIPELINE_RESULT__ " + json.dumps(summary_payload),
                "max_turns": 1,  # Just present the final results, no tool calls needed
            },
            start_to_close_timeout=timedelta(minutes=2),
        )

        # Final state update from agent's summary message
        self._state_dict = agent_result["state"]
        self._latest_response = agent_result["response"]

        # Ensure canvas_path is preserved
        if agent_result.get("canvas_path"):
            self._canvas_path = agent_result["canvas_path"]
        elif canvas_path:
            self._canvas_path = canvas_path
            self._state_dict["canvas_path"] = canvas_path

        self._completed = True
        workflow.logger.info("Workflow completed successfully")

    @workflow.run
    async def run(self) -> str:
        # Initial greeting turn (no user input yet)
        await self._execute_turn(user_message=None)

        while not self._completed:
            await workflow.wait_condition(lambda: len(self._pending_user_messages) > 0)
            message = self._pending_user_messages.pop(0)
            await self._execute_turn(user_message=message)

            # Check if quote is complete (agent's tool will set canvas_path)
            if self._state_dict.get("canvas_path"):
                self._canvas_path = self._state_dict["canvas_path"]
                self._completed = True
                break

        return self._canvas_path or ""

    @workflow.signal
    async def submit_user_input(self, message: str) -> None:
        self._pending_user_messages.append(message)

    @workflow.query
    def latest_response(self) -> Optional[str]:
        return self._latest_response

    @workflow.query
    def conversation_history(self) -> List[Dict[str, str]]:
        return list(self._state_dict.get("conversation_history", []))

    @workflow.query
    def status(self) -> Dict[str, Any]:
        return {
            "completed": self._completed,
            "canvas_path": self._canvas_path,
        }
