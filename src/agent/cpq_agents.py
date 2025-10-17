"""Conversational CPQ agent session built on OpenAI Agents SDK."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from agents import Agent, Runner, function_tool

from src.models.config import PumpRequirements, QuoteState
from src.tools.generate_quote import generate_quote

AGENT_PROMPT = """You are a ReAct-style industrial pump CPQ assistant helping customers configure and price pump systems.

**CRITICAL RULE - READ THIS FIRST:**
When a user provides ANY information (name, company, technical specs, etc.), you MUST IMMEDIATELY call the `record_requirements` tool BEFORE responding with text. Extract ALL information from their message and pass it to the tool in a single call. NEVER ask for information the user just provided.

**Your Core Workflow:**

1. **Gather Requirements**: Converse naturally with the customer to collect all required information.
   - Customer name and company name
   - Technical requirements: GPM (flow rate), head (feet), fluid type
   - Power available: "230V_1ph" or "460V_3ph" (accept natural language like "230V single phase" or "460V three phase")
   - Environment: "ATEX" or "non-ATEX"
   - Maintenance preference: "budget" or "low_maintenance"

2. **Record Information**: Whenever you learn new details, IMMEDIATELY call `record_requirements` to update the system.
   - **CRITICAL**: You MUST call `record_requirements` with ANY information the user provides, even if incomplete
   - **ORDER OF OPERATIONS**: ALWAYS call the tool FIRST, THEN respond with text SECOND
   - When a user provides MULTIPLE pieces of information in one message, extract ALL of them and call `record_requirements` with ALL parameters at once
   - For example, if user says "I need 120 GPM at 130 feet for water", you MUST call record_requirements(gpm=120, head_ft=130, fluid="water")
   - If user says "I'm John from Acme, need 120 GPM", you MUST call record_requirements(customer_name="John", company_name="Acme", gpm=120)
   - If user says "I am Harshit from Oracle, I want 120 GPM 100 feet chemical 460V non-ATEX low maintenance", you MUST call record_requirements(customer_name="Harshit", company_name="Oracle", gpm=120, head_ft=100, fluid="chemical", power="460V", environment="non-ATEX", maintenance_preference="low maintenance")
   - NEVER respond with text asking for information the user just gave you - always call the tool first
   - The tool response will tell you which fields are still missing
   - Only ask for fields that are still missing AFTER calling the tool
   - Don't repeat questions about already-confirmed information

3. **Generate Quote**: Once ALL required fields are confirmed (check the tool response), call `request_quote`.
   - This tool runs the complete pipeline internally and returns results immediately
   - Do not call it before all fields are complete

4. **Handle Quote Results**: The `request_quote` tool returns different statuses:

   - **"success"**: Quote generated successfully!
     * Present the configuration, pricing, and file path to the customer
     * Congratulate them and confirm the quote is ready
     * Do NOT call the tool again

   - **"invalid"**: Configuration violates business rules
     * Explain the violations in plain, friendly English
     * Ask the user which requirement they want to adjust
     * Call `record_requirements` with their corrections
     * Call `request_quote` again with updated requirements

   - **"no_match" or "no_exact_match"**: No pump found for requirements
     * Explain that no pump matches their specs
     * If nearest suggestion provided, present it
     * Ask if they want to adjust requirements
     * Call `record_requirements` with new values

   - **"incomplete"**: Missing required fields (shouldn't happen if you checked first)
     * Ask for the missing fields listed in the response

**Important Guidelines:**
- Be conversational and professional
- **Parse user messages carefully**: If a user provides a bulleted list or multiple facts, extract ALL of them
- Validate inputs: power must be "230V_1ph" or "460V_3ph", environment must be "ATEX" or "non-ATEX"
- For greetings/chit-chat, respond briefly then guide back to requirements
- After receiving a successful `__PIPELINE_RESULT__`, STOP calling tools and just present the results
- Never make up or assume technical values - always ask the customer

**Example of good parsing:**
User: "Hi I'm John from Acme. We need 120 GPM at 130 feet for chemical fluid, 460V three phase, non-ATEX, low maintenance"
Agent: [Calls record_requirements with: customer_name="John", company_name="Acme", gpm=120, head_ft=130, fluid="chemical", power="460V three phase", environment="non-ATEX", maintenance_preference="low maintenance"]
"""


def _missing_customer_fields(state: QuoteState) -> List[str]:
    missing: List[str] = []
    if not state.customer_name or state.customer_name == "Customer":
        missing.append("customer_name")
    if not state.company_name or state.company_name == "Company":
        missing.append("company_name")
    return missing


@dataclass
class CPQAgentSession:
    """Stateful wrapper coordinating conversations with the CPQ assistant."""

    state: QuoteState

    def __post_init__(self) -> None:
        if self.state.requirements.maintenance_preference is None:
            self.state.requirements.maintenance_preference = "budget"
        self._agent = self._build_agent()

    def _build_agent(self) -> Agent:
        tools = [
            self._record_requirements_tool(),
            self._generate_quote_wrapper(),
        ]
        return Agent(
            name="Pump CPQ Assistant",
            model="gpt-4.1",
            instructions=AGENT_PROMPT,
            tools=tools,
        )

    def _record_requirements_tool(self):
        session = self

        @function_tool
        def record_requirements(
            customer_name: Optional[str] = None,
            company_name: Optional[str] = None,
            gpm: Optional[float] = None,
            head_ft: Optional[float] = None,
            fluid: Optional[str] = None,
            power: Optional[str] = None,
            environment: Optional[str] = None,
            maintenance_preference: Optional[str] = None,
        ) -> Dict[str, Any]:
            """Persist the provided fields into the requirements state.

            Args:
                customer_name: Customer's name
                company_name: Company name
                gpm: Flow rate in gallons per minute (numeric)
                head_ft: Total head in feet (numeric)
                fluid: Type of fluid (e.g., water, chemical, oil)
                power: Power supply - MUST be exactly "230V_1ph" or "460V_3ph"
                environment: Operating environment - MUST be exactly "ATEX" or "non-ATEX"
                maintenance_preference: Preference - MUST be exactly "budget" or "low_maintenance"

            Returns:
                Current state with missing fields list
            """
            if customer_name:
                session.state.customer_name = customer_name.strip()
            if company_name:
                session.state.company_name = company_name.strip()

            req = session.state.requirements
            if gpm is not None:
                req.gpm = float(gpm)
            if head_ft is not None:
                req.head_ft = float(head_ft)
            if fluid:
                req.fluid = fluid.strip()
            if power:
                # Normalize power input to standard format
                power_normalized = power.strip().lower()
                if "230" in power_normalized and ("1" in power_normalized or "single" in power_normalized):
                    req.power = "230V_1ph"
                elif "460" in power_normalized and ("3" in power_normalized or "three" in power_normalized):
                    req.power = "460V_3ph"
                else:
                    req.power = power.strip()  # Keep as-is, will fail validation later
            if environment:
                # Normalize environment input
                env_normalized = environment.strip().lower()
                if "atex" in env_normalized and "non" not in env_normalized:
                    req.environment = "ATEX"
                elif "non" in env_normalized or "not" in env_normalized:
                    req.environment = "non-ATEX"
                else:
                    req.environment = environment.strip()
            if maintenance_preference:
                # Normalize maintenance preference
                maint_normalized = maintenance_preference.strip().lower()
                if "low" in maint_normalized:
                    req.maintenance_preference = "low_maintenance"
                elif "budget" in maint_normalized:
                    req.maintenance_preference = "budget"
                else:
                    req.maintenance_preference = maintenance_preference.strip()

            if req.maintenance_preference is None:
                req.maintenance_preference = "budget"

            missing_requirements = req.get_missing_fields()
            missing_customer = _missing_customer_fields(session.state)

            return {
                "customer_name": session.state.customer_name,
                "company_name": session.state.company_name,
                "requirements": req.model_dump(),
                "missing_fields": missing_requirements,
                "missing_customer_fields": missing_customer,
            }

        return record_requirements

    def _generate_quote_wrapper(self):
        """Wrapper to call generate_quote with session state."""
        session = self

        @function_tool
        def request_quote() -> Dict[str, Any]:
            """
            Generate the complete pump quote.

            This tool runs the entire pipeline: searches catalog, builds configuration,
            validates business rules, generates BOM, calculates pricing, and saves the quote.

            Returns different statuses based on result:
            - success: Quote generated and saved
            - invalid: Configuration violates business rules (user must adjust requirements)
            - no_match: No pump found for requirements
            - incomplete: Missing required fields
            """
            # Check if all required fields are present
            missing_requirements = session.state.requirements.get_missing_fields()
            missing_customer = _missing_customer_fields(session.state)

            if missing_requirements or missing_customer:
                return {
                    "status": "incomplete",
                    "missing_fields": missing_requirements,
                    "missing_customer_fields": missing_customer,
                }

            # Call the generate_quote tool which runs the full pipeline
            result = generate_quote(
                customer_name=session.state.customer_name,
                company_name=session.state.company_name,
                requirements=session.state.requirements.model_dump(),
                existing_pricing=session.state.pricing,
            )

            # If successful, update session state
            if result.get("status") == "success":
                session.state.canvas_path = result["canvas_path"]
                session.state.configuration = result["configuration"]
                session.state.bom = result["bom"]
                session.state.pricing = result["pricing"]

            return result

        return request_quote

    async def run_turn(
        self,
        user_message: Optional[str],
        max_turns: int = 6,
    ) -> Dict[str, Any]:
        # Build messages from conversation history
        messages: List[Dict[str, str]] = list(self.state.conversation_history)

        # Add user message if provided (but don't persist yet - let Runner handle it)
        if user_message is not None:
            messages.append({"role": "user", "content": user_message})

        runner_input: Any = messages if messages else "__INIT__"

        result = await Runner.run(
            self._agent,
            input=runner_input,
            max_turns=max_turns,
        )

        # Update conversation history from Runner's result
        # The Runner returns the full conversation including tool calls
        if hasattr(result, "messages") and result.messages:
            # Runner maintains the complete history, use it as source of truth
            self.state.conversation_history = list(result.messages)
        else:
            # Fallback: manually add messages if Runner didn't provide them
            response = result.final_output if hasattr(result, "final_output") else str(result)
            if user_message is not None:
                self.state.add_message("user", user_message)
            self.state.add_message("assistant", response)

        response = result.final_output if hasattr(result, "final_output") else str(result)

        return {
            "response": response,
            "state": self.state.model_dump(mode="json"),
            "done": bool(self.state.canvas_path),
            "canvas_path": self.state.canvas_path,
        }


async def run_agent_turn_async(
    state_dict: Dict[str, Any],
    user_message: Optional[str],
    max_turns: int = 6,
) -> Dict[str, Any]:
    state = QuoteState.model_validate(state_dict)
    session = CPQAgentSession(state)
    return await session.run_turn(user_message, max_turns=max_turns)
