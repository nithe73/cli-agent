from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI as GoogleGenAI
from pydantic import BaseModel
from typing import Literal, Annotated
from langchain.messages import SystemMessage, HumanMessage, AIMessage
from langchain.agents import AgentState
from langgraph.graph import StateGraph, START, END
from pathlib import Path
from langchain.agents.middleware import after_agent, dynamic_prompt, ModelRequest
from langgraph.runtime import Runtime
from langgraph.checkpoint.memory import InMemorySaver
import sys
from .tools.config import MODEL_NAME

PROMPTS_DIR = Path(__file__).parent / "prompts"


def _load_prompt_md(filename: str) -> str:
    prompt_path = PROMPTS_DIR / filename
    if not prompt_path.exists():
        raise FileNotFoundError(f"Missing prompt file: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8")

from .tools.filesystem import (
    read_file_lines,
    get_directory_tree,
    get_file_info,
    find_files,
    search_with_ripgrep,
)
from .tools.code_parser import (
    search_code_semantically,
    get_symbol_definition,
    search_code_by_text,
    search_code_by_regex,
)

from .tools.process import (
    run_command,
    get_shell_history,
)


ERROR_ANALYZER_PROMPT = _load_prompt_md("error_analyzer.md")
OUTPUT_BACKTRACER_PROMPT = _load_prompt_md("output_backtracer.md")
CODE_ANALYZER_PROMPT = _load_prompt_md("code_analyzer.md")
ROOT_AGENT_PROMPT = _load_prompt_md("llm.md")
FIRST_LEVEL_ANALYZER_PROMPT = _load_prompt_md("first_level_analyzer.md")


def create_system_prompt(prompt_text: str) -> SystemMessage:
    return SystemMessage(content=prompt_text)

class CustomAgentState(AgentState):
    active_agent: str
    is_required_first_level_analysis: bool = True


class RootLLMResponseStructure(BaseModel):
    message : str
    active_agent: Literal["error_analyzer", "output_backtracer", "code_analyzer", None]
    is_required_first_level_analysis: bool


class AIAgent:
    def __init__(self):
        self.llm = GoogleGenAI(model=MODEL_NAME, temperature=0)
        self.sub_agent = self._create_sub_agent()
        self.first_level_analyzer = self._create_first_level_analyzer()
        self.agent = self._build_graph()
    
    @staticmethod
    @dynamic_prompt
    def _dynamic_system_prompt(request: ModelRequest) -> SystemMessage:
        active_agent = request.state.get("active_agent")
        
        if active_agent == "error_analyzer":
            prompt_text = ERROR_ANALYZER_PROMPT
        elif active_agent == "output_backtracer":
            prompt_text = OUTPUT_BACKTRACER_PROMPT
        elif active_agent == "code_analyzer":
            prompt_text = CODE_ANALYZER_PROMPT
        else:
            prompt_text = CODE_ANALYZER_PROMPT  # Default fallback
        return create_system_prompt(prompt_text)
    
    def _create_sub_agent(self):
        return create_agent(
            model=self.llm,
            middleware=[self._dynamic_system_prompt],
            state_schema=CustomAgentState,
            tools=[
                read_file_lines,
                get_directory_tree,
                get_file_info,
                find_files,
                search_with_ripgrep,
                search_code_semantically,
                get_symbol_definition,
                search_code_by_text,
                search_code_by_regex,
                run_command,
                get_shell_history,
            ],
        )
    
    @staticmethod
    @after_agent
    def _reset_first_level_analysis_flag(state: CustomAgentState, runtime: Runtime):
        return {
            "is_required_first_level_analysis": False,
        }
    
    def _create_first_level_analyzer(self):
        return create_agent(
            model=self.llm,
            system_prompt=create_system_prompt(FIRST_LEVEL_ANALYZER_PROMPT),
            state_schema=CustomAgentState,
            middleware=[self._reset_first_level_analysis_flag],
            tools=[
                read_file_lines,
                get_directory_tree,
                get_file_info,
                find_files,
                search_with_ripgrep,
                run_command,
                get_shell_history,
            ],
        )
    
    def _root_llm(self, state: CustomAgentState):
        model = self.llm.with_structured_output(RootLLMResponseStructure)
        response = model.invoke([create_system_prompt(ROOT_AGENT_PROMPT)] + state["messages"])
        active_agent = getattr(response, "active_agent")
        return {
            "messages": state["messages"] + [AIMessage(content=response.message)],
            "active_agent": active_agent,
            "is_required_first_level_analysis": response.is_required_first_level_analysis,
        }
    
    def _router(self, state: CustomAgentState):
        if state["is_required_first_level_analysis"]:
            return "first_level_analyzer"
        else:
            return "sub_agent"
    
    def _build_graph(self):
        checkpointer = InMemorySaver()

        graph = StateGraph(CustomAgentState)

        graph.add_node("root", self._root_llm)
        graph.add_node("first_level_analyzer", self.first_level_analyzer)
        graph.add_node("sub_agent", self.sub_agent)

        graph.add_edge(START, "root")
        graph.add_conditional_edges("root", self._router, {
            "first_level_analyzer": "first_level_analyzer",
            "sub_agent": "sub_agent",
        })

        # After first-level triage, always proceed to the specialist sub-agent.
        graph.add_edge("first_level_analyzer", "sub_agent")
        graph.add_edge("sub_agent", END)

        
        
        return graph.compile(checkpointer=checkpointer)
    

    def chat(self, prompt: str):
        """Send a message and get response"""
        message = HumanMessage(content=[{'type' : 'text', 'text': prompt}])
        config = {"configurable": {"thread_id": "cli_session_001"}}
        
        result = self.agent.invoke({"messages": [message]}, config=config)
        return result["messages"]
    
    def stream_chat(self, prompt: str):
        message = HumanMessage(content=[{'type' : 'text', 'text': prompt}])
        config = {"configurable": {"thread_id": "cli_session_001"}}
        
        for chunk in self.agent.stream({"messages": [message]}, config=config):
            yield chunk
    
    def reset(self):
        print("Conversation history reset. Use a new AIAgent instance or different thread_id for fresh state.")
    